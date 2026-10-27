"""Exclusive output publication, including filesystems without hard links."""
import errno
import hashlib
import os
from pathlib import Path


def sha256(path, cancelled=lambda:False):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(8*1024**2),b''):
            if cancelled():raise RuntimeError('결과 저장 중지됨')
            h.update(block)
    return h.hexdigest()


def stamp(path):
    s=Path(path).lstat()
    return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns


def publish(part, target, cancelled=lambda:False):
    """Never replace a destination. Copy/hash on exFAT; retain part on failure."""
    part,target=Path(part),Path(target)
    if part.is_symlink() or not part.is_file():raise ValueError('잘못된 작업용 출력 파일')
    if cancelled():raise RuntimeError('결과 저장 중지됨')
    try:os.link(part,target)
    except OSError as error:
        supported={getattr(errno,name,-1) for name in ('EPERM','EXDEV','ENOSYS','ENOTSUP','EOPNOTSUPP')}
        # Windows ERROR_INVALID_FUNCTION / ERROR_NOT_SUPPORTED may map to EINVAL.
        if error.errno not in supported and getattr(error,'winerror',None) not in (1,50):raise
        original=stamp(part);owned=None
        try:
            # The final name is visible during this fallback. It is not complete
            # until the caller records done after the copy/hash check.
            with target.open('xb') as destination:
                owned=os.fstat(destination.fileno())
                h=hashlib.sha256()
                with part.open('rb') as source:
                    for block in iter(lambda:source.read(8*1024**2),b''):
                        if cancelled():raise RuntimeError('결과 저장 중지됨')
                        destination.write(block);h.update(block)
                destination.flush();os.fsync(destination.fileno())
            if original!=stamp(part) or target.stat().st_size!=original[2] or sha256(target,cancelled)!=h.hexdigest():
                raise ValueError('결과 저장 크기/SHA256 검증 실패')
        except BaseException:
            if owned is not None:
                try:
                    current=target.lstat()
                    if not target.is_symlink() and (current.st_dev,current.st_ino)==(owned.st_dev,owned.st_ino):target.unlink()
                except OSError:pass
            raise
    warnings=[]
    try:part.unlink()
    except OSError:warnings.append('검증된 결과는 저장됐지만 작업용 파일 정리 보류: '+str(part))
    return warnings


def retire_staging_copy(source, destination, expected_sha256, staging_root, output_root, protected_inputs=()):
    """User-authorized deduplication; keep a tiny link for a running legacy app.

    Only exact allowlisted staging files with a freshly verified delivered copy
    are replaced. Never use this on original media or on the SSD destination.
    """
    source,destination=Path(source),Path(destination)
    stage,out=Path(staging_root).resolve(),Path(output_root).resolve()
    if source.is_symlink():
        if destination.is_file() and source.resolve()==destination.resolve() and destination.resolve().is_relative_to(out):return 0
        raise ValueError('다른 위치로 연결된 작업용 파일')
    src,dst=source.resolve(strict=True),destination.resolve(strict=True)
    protected={Path(p).resolve() for p in protected_inputs}
    if src in protected or dst in protected:raise ValueError('원본 영상은 정리할 수 없습니다.')
    if not src.is_relative_to(stage) or not dst.is_relative_to(out) or src==dst or destination.is_symlink():
        raise ValueError('허용된 작업/출력 경로가 아닙니다.')
    if stage==out or stage.is_relative_to(out) or out.is_relative_to(stage):raise ValueError('작업/출력 루트를 분리하세요.')
    original,delivered=stamp(source),stamp(destination)
    if original[2]!=delivered[2] or sha256(source)!=expected_sha256 or sha256(destination)!=expected_sha256:
        raise ValueError('SSD 사본 검증 실패 · 내부 파일을 유지합니다.')
    if stamp(source)!=original or stamp(destination)!=delivered:raise ValueError('검증 중 파일 변경 감지')
    import uuid
    link=source.parent/('.ls-delivered-'+uuid.uuid4().hex)
    try:
        link.symlink_to(destination.resolve())
        if stamp(source)!=original or stamp(destination)!=delivered:raise ValueError('정리 전 파일 변경 감지')
        os.replace(link,source)
    finally:link.unlink(missing_ok=True)
    return original[2]
