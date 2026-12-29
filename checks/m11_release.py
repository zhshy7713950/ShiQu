"""Check the local M11 candidate pair without exporting signing identities."""
import hashlib
import plistlib
import tarfile
import zipfile
from pathlib import Path

from server.app import VERSION


def members():
    files = [Path('server/square.json'), *Path('server').glob('*.py'), Path('checks/__init__.py'), Path('checks/verify_restore.py')]
    return {**{str(p):p for p in files if not p.name.startswith('.')},
            'requirements.txt':Path('server/requirements.txt'),
            'm5-catalog.json':Path('catalog/sources.json')}


def verify(ipa, nas):
    with zipfile.ZipFile(ipa) as app:
        prefix = 'Payload/Shiqu.app/'
        info = plistlib.loads(app.read(prefix+'Info.plist'))
        if (info['CFBundleShortVersionString'],info['CFBundleVersion'],info['CFBundleIdentifier']) != (
                VERSION,'23','local.shiyue.Shiqu'):
            raise ValueError('IPA 版本或标识不符')
        for name in ('Shiqu','embedded.mobileprovision','_CodeSignature/CodeResources'):
            if not app.getinfo(prefix+name).file_size:
                raise ValueError('安装包缺少签名或程序')
    expected = members()
    with tarfile.open(nas) as package:
        if sorted(package.getnames()) != sorted(expected):
            raise ValueError('NAS 清单不符')
        for name,path in expected.items():
            if not package.getmember(name).isfile() or package.extractfile(name).read() != path.read_bytes():
                raise ValueError(f'NAS 文件不符 {name}')
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ipa,nas)}


if __name__ == '__main__':
    nas = Path('.build/m11/shiqu-src.tar.gz')
    nas.parent.mkdir(exist_ok=True,parents=True)
    with tarfile.open(nas,'w:gz') as package:
        for name,path in sorted(members().items()):
            info = tarfile.TarInfo(name)
            info.size = path.stat().st_size
            with path.open('rb') as source:
                package.addfile(info,source)
    for name,digest in verify(Path(f'.build/ipa/Shiqu-{VERSION}-b23-signed.ipa'),nas).items():
        print(digest,name)
