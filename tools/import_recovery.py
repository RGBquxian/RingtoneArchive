"""入库的中断检查和恢复。报告只记录证据，移动路径由受约束的事务名和资源目录重建。"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat

NAME = re.compile(r"import_[0-9]{8}_[0-9]{6}_[a-z0-9_]{8}")
PENDING = {"committing", "recovering", "recovery_required"}


def _regular(path):
    """不跟随符号链接、目录联接、重解析点或非常规文件。"""
    st = path.lstat()
    if (stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400 or
            not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode))):
        raise ValueError("路径含链接或非常规对象：" + str(path))
    return st


def _file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.digest()


def fingerprint(path):
    """文件按内容，目录按相对路径、类型和内容计算摘要。缺失和空目录不同。"""
    try:
        st = _regular(path)
    except FileNotFoundError:
        return None
    if stat.S_ISREG(st.st_mode):
        return _file_hash(path).hex()
    digest = hashlib.sha256(b"index-tree-v1\0")

    def visit(folder):
        for child in sorted(folder.iterdir(), key=lambda p: p.name):
            item = _regular(child)
            name = child.relative_to(path).as_posix().encode("utf-8")
            if stat.S_ISDIR(item.st_mode):
                digest.update(b"D" + name + b"\0")
                visit(child)
            else:
                digest.update(b"F" + name + b"\0" + _file_hash(child))

    visit(path)
    return digest.hexdigest()


def areas(dest, index, transaction):
    prefix = ".ringtone-stage-" + transaction
    return dest.parent / (prefix + "-zip"), index.parent / (prefix + "-index")


def resources(library, index):
    return library / ".ringtone-import.lock", index.parent / ("." + index.name + ".import.lock")


def identity(report):
    return {"pid": report["owner_pid"], "transaction": report["transaction"]}


def lock_owner(path):
    try:
        _regular(path)
    except FileNotFoundError:
        return None
    try:
        owner = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        owner = None
    if not isinstance(owner, dict):
        return {"unknown": True}
    return owner


@contextmanager
def active(private, *, create=False):
    """进程退出会释放内核锁。即使 PID 重用或长时间无日志，也不能抢活跃事务。"""
    path = private / "active.lock"
    if create:
        with path.open("xb") as stream:
            stream.write(b"1")
    if not stat.S_ISREG(_regular(path).st_mode):
        raise ValueError("缺少活动锁")
    with path.open("r+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("导入或恢复仍在运行，未更改任何资源") from exc
        yield  # 关闭句柄自动释放，崩溃时也不依赖 finally。


def private_dir(reports, transaction):
    if not NAME.fullmatch(transaction):
        raise ValueError("请提供 import_reports 下的事务目录名")
    private = reports / transaction
    if private.resolve() != private or not private.is_dir():
        raise ValueError("事务目录不存在或指向链接")
    return private


def _paths(private, report, expected_root=None, expected_index=None):
    if (not isinstance(report, dict) or report.get("transaction") != private.name
            or type(report.get("owner_pid")) is not int
            or report.get("recovery_version") != 1):
        raise ValueError("事务标识不匹配或缺少恢复记录")
    library = Path(report["source_root"])
    index = Path(report["index_dir"])
    dest = Path(report["target"])
    if (library.resolve() != library or index.resolve() != index or dest.resolve() != dest
            or index == index.parent or dest.parent.parent != library or dest.suffix.lower() != ".zip"
            or dest.parent.name != report["brand"] or dest.stem != report["name"]
            or index.is_relative_to(library) or library.is_relative_to(index)
            or private.is_relative_to(index) or index.is_relative_to(private.parent)
            or private.is_relative_to(library) or not library.is_dir()):
        raise ValueError("事务路径不安全、重叠或发生变化")
    if expected_root is not None and (library != Path(expected_root) or index != Path(expected_index)):
        raise ValueError("所选素材库或索引目录与事务记录不符")
    za, ia = areas(dest, index, private.name)
    if za.resolve() != za or ia.resolve() != ia:
        raise ValueError("暂存目录指向链接")
    return library, index, {"zip": (dest, za / "previous", za / "incoming.part"),
                            "index": (index, ia / "previous", ia / "candidate")}


def _snapshot(paths):
    return {role: {key: fingerprint(path) for key, path in zip(("live", "previous", "staged"), parts)}
            for role, parts in paths.items()}


def _digest(report, key, role):
    digest = report[key][role]
    if digest is None and key == "before":
        return None
    if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError(f"{role} 缺少可信的 {key} 摘要")
    return digest


def _undo_plan(report, paths, observed):
    """同时证明两组可回退后才能动第一份文件。允许在任一更名之后重入。"""
    moves = []
    for role in ("index", "zip"):
        target, previous, staged = paths[role]
        old, new = _digest(report, "before", role), _digest(report, "after", role)
        seen = observed[role]
        live = seen["live"]
        # 每次更名只改变一个位置。相同内容的新旧包也能按位置区分。
        if seen == {"live": old, "previous": None, "staged": new}:
            continue
        if seen == {"live": new, "previous": old, "staged": None}:
            moves.append((target, staged, new))
        elif seen != {"live": None, "previous": old, "staged": new}:
            raise ValueError(f"{role} 摘要或位置冲突，已保留现场")
        if old is not None:
            moves.append((previous, target, old))
    return moves


def inspect(private, *, expected_root=None, expected_index=None):
    """仅检查，不创建文件、不释放锁。返回可供 CLI 输出的视图及内部恢复计划。"""
    filename = private / "report.json"
    _regular(filename)
    report = json.loads(filename.read_text(encoding="utf-8"))
    library, index, paths = _paths(private, report, expected_root, expected_index)
    locks = resources(library, index)
    owners = {str(lock): lock_owner(lock) for lock in locks}
    seen = _snapshot(paths)
    view = {"transaction": private.name, "status": report["status"], "step": report.get("step"),
            "owner_pid": report["owner_pid"], "locks": owners, "before": report.get("before"),
            "after": report.get("after"), "observed": seen,
            "locations": {k: dict(zip(("live", "previous", "staged"), map(str, items)))
                          for k, items in paths.items()}}
    return view, report, locks, paths


def move_without_overwrite(src, dst, digest):
    if fingerprint(src) != digest or os.path.lexists(dst) or dst.parent.resolve() != dst.parent:
        raise ValueError(f"恢复前路径或内容发生变化，已停止：{src} → {dst}")
    src.rename(dst)  # Windows 上目标已存在时直接失败，绝不覆盖。


def recover(private, library, index, write_report, now):
    """成功报告是提交点。此前一律恢复旧组合，保留退出时的候选文件供核查。"""
    with active(private):
        view, report, locks, paths = inspect(private, expected_root=library, expected_index=index)
        phase = report["status"]
        owners = list(view["locks"].values())
        token = identity(report)
        if phase in ("success", "recovered") and not any(owner == token for owner in owners):
            return {"transaction": private.name, "status": phase, "changed": False}
        if any(owner is not None and owner != token for owner in owners):
            raise ValueError("锁属于其他事务或格式无效，拒绝恢复")
        if phase in PENDING or phase == "staging":
            if owners != [token, token]:
                raise ValueError("两个资源锁不完整，拒绝恢复")
        if phase not in PENDING | {"staging", "acquiring", "recovered", "success"}:
            raise ValueError("该报告不支持自动恢复，已保留现场")
        observed = view["observed"]
        if phase in PENDING:
            plan = _undo_plan(report, paths, observed)
            report.update(status="recovering", step="rollback")
            write_report(private / "report.json", report)
            for source, dest, digest in plan:
                move_without_overwrite(source, dest, digest)
        if phase == "acquiring":
            # 在建立两个资源锁的间隙退出，尚未修改正式资源。
            report["before"] = {k: v["live"] for k, v in observed.items()}
        expected = "after" if phase == "success" else "before"
        for role, (target, previous, _) in paths.items():
            if fingerprint(target) != _digest(report, expected, role):
                raise ValueError(f"{role} 正式资源与记录不符，保留全部锁")
            if phase != "success" and os.path.lexists(previous):
                raise ValueError(f"{role} 仍有原件未恢复")
        if phase not in ("success", "recovered"):
            report.update(status="recovered", step="original_restored", recovered_at=now())
            write_report(private / "report.json", report)
        for lock in locks:
            if lock_owner(lock) == token:
                lock.unlink()
        return {"transaction": private.name, "status": report["status"], "changed": True,
                "preserved": [str(p) for parts in paths.values() for p in parts[1:] if p.exists()]}
