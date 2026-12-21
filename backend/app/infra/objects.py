"""只在鉴权后使用内部键。需要文件路径的解析器只拿到短生命周期的私有副本。"""
import asyncio
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

from minio import Minio
from minio.error import MinioException, S3Error
from urllib3 import PoolManager, Timeout
from urllib3.exceptions import HTTPError

from app.files.storage import Storage, validate_key


class StorageError(Exception):
    pass


@contextmanager
def object_errors():
    try:
        yield
    except S3Error as exc:
        if exc.code in ('NoSuchKey', 'NoSuchObject'):
            raise FileNotFoundError('对象不存在') from None
        raise StorageError('对象服务请求失败') from None
    except (MinioException, HTTPError, OSError):
        raise StorageError('对象服务暂不可用') from None


class MinioStorage:
    key = staticmethod(Storage.key)

    def __init__(self, client, bucket):
        self.client = client
        self.bucket = bucket

    @classmethod
    def connect(cls, settings):
        if not settings.minio_endpoint:
            if settings.write_backend == 'minio':
                raise StorageError('未配置对象存储地址')
            return None
        if not settings.minio_access_key or not settings.minio_secret_key:
            raise StorageError('未配置对象存储凭据')
        client = Minio(settings.minio_endpoint, secure=settings.minio_secure,
                       access_key=settings.minio_access_key.get_secret_value(),
                       secret_key=settings.minio_secret_key.get_secret_value(),
                       http_client=PoolManager(timeout=Timeout(connect=3, read=60), retries=False))
        return cls(client, settings.minio_bucket)

    def prepare(self):
        with object_errors():
            if not self.client.bucket_exists(self.bucket):
                try:
                    self.client.make_bucket(self.bucket)
                except S3Error as exc:
                    if exc.code != 'BucketAlreadyOwnedByYou':
                        raise
            try:
                policy = self.client.get_bucket_policy(self.bucket)
            except S3Error as exc:
                if exc.code == 'NoSuchBucketPolicy':
                    return
                raise
            if policy:
                raise StorageError('请使用未配置公共访问策略的专用私有桶')

    async def put(self, key, data):
        validate_key(key)
        with TemporaryFile() as stream:
            async for block in data:
                await asyncio.to_thread(stream.write, block)
            size = stream.tell()
            stream.seek(0)
            with object_errors():
                await asyncio.to_thread(self.client.put_object, self.bucket, key, stream, size)

    @contextmanager
    def reader(self, key):
        validate_key(key)
        with object_errors():
            response = self.client.get_object(self.bucket, key)
            try:
                yield response
            finally:
                response.close()
                if hasattr(response, 'release_conn'):
                    response.release_conn()

    @contextmanager
    def local_file(self, key):
        with TemporaryDirectory() as root:
            path = Path(root) / 'content'
            with self.reader(key) as response, path.open('xb') as stream:
                while block := response.read(256 * 1024):
                    stream.write(block)
            yield path

    async def open(self, key):
        validate_key(key)
        with object_errors():
            response = await asyncio.to_thread(self.client.get_object, self.bucket, key)
            try:
                while block := await asyncio.to_thread(response.read, 256 * 1024):
                    yield block
            finally:
                response.close()
                if hasattr(response, 'release_conn'):
                    response.release_conn()

    async def delete(self, key):
        validate_key(key)
        with object_errors():
            await asyncio.to_thread(self.client.remove_object, self.bucket, key)
