"""只生成本地测试数据，不依赖外部 ZIP 或录音。"""
import io
import wave
import zipfile


def sample_audio():
    """生成 32 毫秒的合成测试信号。"""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 1, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(range(256)))
    return buffer.getvalue()


def write_sample_zip(path, entry="Alarm tones/测试 01.wav"):
    path.parent.mkdir(parents=True, exist_ok=True)
    audio = sample_audio()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(entry, audio)
    return audio
