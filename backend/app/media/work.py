"""每个上传任务独占一个取消信号；只停止自己启动的进程。"""
import asyncio
import subprocess
import sys
import threading
from pathlib import Path


class MediaError(ValueError):
    """可以直接展示给用户的错误，不包含原始 stderr 或路径。"""


async def cancellable(call, stop):
    """撤销本地网络等待；上游已受理的调用仍可能计费。"""
    pending = asyncio.create_task(call)
    stopped = asyncio.create_task(stop.wait())
    try:
        await asyncio.wait((pending, stopped), return_when=asyncio.FIRST_COMPLETED)
        if stop.is_set():
            return None
        return pending.result()
    finally:
        for task in (pending, stopped):
            if not task.done():
                task.cancel()
        await asyncio.gather(pending, stopped, return_exceptions=True)


class Work:
    def __init__(self, settings=None):
        self.settings = settings
        self.cancelled = threading.Event()
        self.stop = asyncio.Event()
        self.frame_model = None
        self.frames = []
        self.process = None

    def cancel(self):
        self.cancelled.set()
        self.stop.set()
        child = self.process
        if child and child.poll() is None:
            child.kill()

    def run(self, args, *, data=None, timeout=30, label='媒体处理', capture_info=False):
        if self.cancelled.is_set():
            raise MediaError('处理已取消')
        try:
            child = subprocess.Popen(args, stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE if capture_info else subprocess.DEVNULL, shell=False,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except OSError as exc:
            raise MediaError(f'{label}工具不可用，请检查本地安装和路径') from exc
        self.process = child
        try:
            if self.cancelled.is_set():
                child.kill()
            try:
                result, info = child.communicate(input=data, timeout=timeout)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
                raise MediaError(f'{label}超时，请缩短文件或调整处理时间') from None
            if self.cancelled.is_set():
                raise MediaError('处理已取消')
            if child.returncode:
                raise MediaError(f'{label}失败，请检查文件格式、解码器和本地模型')
            return (result, info) if capture_info else result
        finally:
            self.process = None
            if child.poll() is None:
                child.kill()
            child.wait()

    def python(self, module, *args, **kwargs):
        # 子进程不从上传目录导入代码，也不解析用户给出的脚本路径。
        return self.run([sys.executable, '-I', str(Path(__file__).with_name('worker.py')), module, *args], **kwargs)
