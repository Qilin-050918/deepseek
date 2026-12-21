"""独立本地推理进程；只处理字节或后端生成的私有路径。"""
import sys
from io import BytesIO
from math import ceil


def render(data, number):
    import pypdfium2 as pdfium
    with pdfium.PdfDocument(data) as pdf:
        page = pdf[number - 1]
        width, height = page.get_size()
        if min(width, height) <= 0 or ceil(width * 2) * ceil(height * 2) > 25_000_000:
            raise ValueError('扫描页像素超限')
        bitmap = page.render(scale=2, limit_image_cache=True)
        try:
            buffer = BytesIO()
            bitmap.to_pil().save(buffer, format='PNG')
            return buffer.getvalue()
        finally:
            bitmap.close()
            page.close()


def recognize(data, page):
    from rapidocr_onnxruntime import RapidOCR
    if page:
        data = render(data, page)
    engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    lines, _ = engine(data)
    return '\n'.join(line[1] for line in lines or [] if line[2] >= .5)


def speech(path):
    import json
    import os
    os.environ['HF_HUB_OFFLINE'] = '1'
    import numpy as np
    from faster_whisper import WhisperModel
    pcm = np.frombuffer(sys.stdin.buffer.read(), dtype='<i2').astype(np.float32) / 32768
    model = WhisperModel(path, device='cpu', compute_type='int8', local_files_only=True, cpu_threads=2)
    segments, _ = model.transcribe(pcm, beam_size=3, vad_filter=True)
    return json.dumps([(s.start, s.end, s.text) for s in segments]).encode()


if __name__ == '__main__':
    if sys.argv[1] == 'speech':
        sys.stdout.buffer.write(speech(sys.argv[2]))
    elif sys.argv[1] == 'ocr':
        result = recognize(sys.stdin.buffer.read(), int(sys.argv[2]))
        sys.stdout.buffer.write(result.encode('utf8'))
