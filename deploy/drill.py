"""只用新建的两个随机 Compose 项目，绝不导入用户提供的 SQL 或读取既有卷。"""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
from uuid import uuid4

import httpx

HERE = Path(__file__).resolve().parent
DOCKER = ['docker', '--context', 'desktop-linux']
# 仅打包本次合成样例的少量原件与解析结果，不还原归档路径、软链接或可执行位。
SAVE = '''
import base64,json,pathlib,re
files={}
for p in pathlib.Path('/data/storage/private').iterdir():
    if not re.fullmatch('[0-9a-f]{32}',p.name) or p.is_symlink() or p.stat().st_size>1000000:
        raise ValueError('非演练样例')
    files[p.name]=base64.b64encode(p.read_bytes()).decode()
print(json.dumps(files,sort_keys=True))
'''
LOAD = '''
import base64,json,pathlib,re,sys
files=json.load(sys.stdin)
root=pathlib.Path('/data/storage/private')
root.mkdir(exist_ok=False)
for key,data in files.items():
    if not re.fullmatch('[0-9a-f]{32}',key):raise ValueError('非演练键')
    with (root/key).open('xb') as f:f.write(base64.b64decode(data,validate=True))
'''


class Stack:
    def __init__(self, project, port):
        self.project = project
        self.url = f'http://127.0.0.1:{port}'
        self.env = dict(os.environ, ZZ_WEB_PORT=str(port), ZZ_WRITE_BACKEND='local')
        for kind, args in [('ps', ['-aq']), ('volume', ['ls', '-q']), ('network', ['ls', '-q'])]:
            if subprocess.check_output(DOCKER + [kind, *args, '--filter', 'label=com.docker.compose.project='+project]).strip():
                raise RuntimeError('项目已存在，拒绝接管')
        with socket.socket() as test:
            test.bind(('127.0.0.1', port))

    def compose(self, *args, data=None):
        cmd = DOCKER + ['compose', '-p', self.project, '-f', 'compose.yaml', '-f', 'compose.test.yaml', *args]
        result = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=HERE, env=self.env, timeout=240)
        if result.returncode:
            print(result.stderr.decode('utf8', 'replace')[-900:])
            raise RuntimeError(f'{self.project} {args[0]} 失败')
        return result.stdout

    def up(self, *services):
        self.compose('up', '-d', '--no-build', '--wait', '--wait-timeout', '160', *services)

    def smoke(self):
        subprocess.run(['node', 'smoke.mjs'], cwd=HERE, env=self.env, check=True)

    def sql(self, query):
        return self.compose('exec', '-T', 'db', 'sh', '-ec',
            'MYSQL_PWD="$MYSQL_PASSWORD" mysql --default-character-set=utf8mb4 -N -B -u zz_app zhizhou_stack',
            data=query).decode().strip()

    def counts(self):
        if self.sql(b'SELECT DATABASE(), CURRENT_USER();') != 'zhizhou_stack\tzz_app@%':
            raise RuntimeError('数据库身份不符')
        names = self.sql(b'SHOW TABLES;').splitlines()
        if not all(re.fullmatch('[a-z_0-9]+', n) for n in names):
            raise ValueError('非演练表名')
        if not names:
            return {}
        counts = self.sql(''.join(f'SELECT COUNT(*) FROM `{n}`;' for n in names).encode())
        return dict(zip(names, map(int, counts.splitlines()), strict=True))

    def offline(self, *args, data=None):
        return self.compose('run', '--rm', '--no-deps', '-T', 'api', 'python', *args, data=data)

    def switch(self, destination):
        result = self.offline('-m', 'scripts.migrate_storage', '--offline-backup-verified', '--to', destination)
        print(result.decode().strip(), flush=True)
        assert self.sql(b'SELECT DISTINCT backend FROM uploads;') == destination
        return result.decode()


class User:
    def __init__(self):
        self.data = dict(username='恢复'+uuid4().hex[:10], password=uuid4().hex)
        self.content = b'RESTORE-28 synthetic lecture'

    def connect(self, stack, *, register=False):
        self.client = httpx.Client(base_url=stack.url, headers={'Origin': stack.url}, timeout=40, trust_env=False)
        def csrf():
            self.client.headers['X-CSRF-Token'] = self.client.get('/api/auth/csrf').json()['csrf_token']
        csrf()
        if register:
            self.post('/auth/register', self.data)
        self.post('/auth/login', self.data)
        csrf()

    def post(self, path, payload):
        return self.client.post('/api' + path, json=payload).raise_for_status().json()

    def upload(self, chat=None):
        row = self.client.post('/api/files', params={'chat_id':chat} if chat else {},
                               files={'files':('sample.txt', self.content)}).raise_for_status().json()['items'][0]
        for _ in range(100):
            status = self.client.get('/api/files/' + row['id']).raise_for_status().json()['status']
            if status == 'ready':
                return row['id']
            if status not in ('queued','running'):
                break
            time.sleep(0.15)
        raise RuntimeError('样例未就绪')

    def ask(self, parent=None):
        data = dict(text='RESTORE-28', kb_id=self.kb, parent_id=parent, request_id=str(uuid4()),
                    models=['offline'], confirmed=True)
        response = self.client.post(f'/api/conversations/{self.chat}/runs', json=data).raise_for_status()
        events = [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith('data:')]
        assert events[-1]['type'] == 'run.completed'
        assert [(e['data']['file_id'], e['data']['locator']) for e in events if e['type']=='citation'] == [(self.file, '第 1 行')]
        return events[-1]['data']['head_id']

    def seed(self, stack):
        self.connect(stack, register=True)
        self.chat = self.post('/conversations', {})['id']
        self.file = self.upload()
        self.kb = self.post('/knowledge-bases', {'name':'恢复讲义'})['id']
        assert self.post('/knowledge-bases/'+self.kb+'/documents', {'file_id':self.file})['status']=='ready'
        self.head = self.ask()
        self.temp = self.post('/conversations', {'temporary':True})['id']
        self.temp_file = self.upload(self.temp)
        assert self.client.get(f'/api/files/{self.temp_file}/download').content == self.content

    def check(self, *, query=False):
        history = self.client.get(f'/api/conversations/{self.chat}/history').raise_for_status().json()
        assert history['turns'] and '本地演练完成' in history['turns'][0]['answer']
        raw = self.client.get(f'/api/files/{self.file}/download').raise_for_status().content
        assert hashlib.sha256(raw).digest() == hashlib.sha256(self.content).digest()
        assert self.client.get(f'/api/files/{self.temp_file}/download').status_code == 404
        assert self.client.get(f'/api/conversations/{self.temp}/history').status_code == 404
        if query:
            self.ask(history['head_id'])
        print('普通历史、文件哈希、临时隔离通过', '；新请求命中原件第 1 行' if query else '', flush=True)


def main():
    if not __debug__:
        raise RuntimeError('演练不能关闭断言')
    key = uuid4().hex[:10]
    backup = HERE.parent / 'backend/.cache/drills' / key
    backup.mkdir(mode=0o700, parents=True, exist_ok=False)
    src, dst = Stack('zzdrill-'+key+'-src', 18081), Stack('zzdrill-'+key+'-dst', 18082)
    print('隔离项目', src.project, dst.project, flush=True)
    user = User()
    try:
        src.up()
        src.smoke()
        user.seed(src)
        src.compose('stop')
        src.up()
        src.smoke()
        user.check(query=True)
        user.client.close()
        src.compose('stop', 'web', 'api')
        counts = src.counts()
        assert counts['uploads'] == counts['kb_documents'] == 1 and counts['conversations'] == 1
        sql = src.compose('exec', '-T', 'db', 'sh', '-ec',
            'MYSQL_PWD="$MYSQL_PASSWORD" mysqldump -u zz_app --single-transaction --quick --no-tablespaces '
            '--set-gtid-purged=OFF --skip-add-drop-table --hex-blob zhizhou_stack')
        blobs = src.offline('-c', SAVE)
        assert len(json.loads(blobs)) == 2
        (backup / 'database.sql').write_bytes(sql)
        (backup / 'files.json').write_bytes(blobs)
        hashes = {name:hashlib.sha256(data).hexdigest() for name,data in [('database.sql',sql),('files.json',blobs)]}
        (backup / 'manifest.json').write_text(json.dumps(dict(tables=counts, sha256=hashes),indent=2), encoding='utf8')
        dst.up('db', 'minio', 'redis')
        if dst.counts():
            raise RuntimeError('恢复目标不为空')
        if (backup/'database.sql').read_bytes()!=sql or (backup/'files.json').read_bytes()!=blobs:
            raise RuntimeError('备份校验失败')
        dst.sql(sql)
        dst.offline('-c', LOAD, data=blobs)
        assert dst.counts() == counts and dst.offline('-c', SAVE) == blobs
        print(f'恢复通过：{len(counts)} 张表逐表行数一致，原件及解析结果逐字节一致', flush=True)
        dst.switch('minio')
        assert '切换 0' in dst.switch('minio')
        dst.env['ZZ_WRITE_BACKEND'] = 'minio'
        dst.up()
        dst.smoke()
        user.connect(dst)
        user.check(query=True)
        dst.compose('stop')
        dst.up()
        dst.smoke()
        user.check(query=True)
        user.client.close()
        dst.compose('stop', 'web', 'api')
        dst.switch('local')
        dst.env['ZZ_WRITE_BACKEND'] = 'local'
        dst.up()
        user.connect(dst)
        user.check(query=True)
        user.client.close()
        assert src.counts()==counts and src.offline('-c', SAVE)==blobs
        src.up()
        user.connect(src)
        user.check(query=True)
        user.client.close()
        print('回滚通过：目标切回本地，原库及原件仍可访问。备份目录：backend/.cache/drills/'+key)
    finally:
        for stack in (dst,src):
            stack.compose('stop')  # 仅本次随机项目，保留卷与备份


if __name__ == '__main__':
    main()
