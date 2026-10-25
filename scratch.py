"""Attempt-owned scratch directories; cleanup must never change a media result."""
from contextlib import contextmanager
from pathlib import Path
import shutil
import tempfile
import time


def cleanup(directory, job, log):
    for attempt in range(4):
        try:
            shutil.rmtree(directory)
            return
        except FileNotFoundError:
            return
        except OSError as error:
            if attempt < 3:
                time.sleep(.1 * (attempt + 1))
                continue
            warning = '임시 파일 정리 보류 (다른 프로그램에서 사용 중이거나 접근 권한 없음): ' + str(directory)
            job.setdefault('cleanup_warnings', []).append(warning)
            try:
                with Path(log).open('a', encoding='utf-8') as stream:
                    stream.write('\n' + warning + ': ' + repr(error) + '\n')
            except OSError:
                pass  # The persisted warning still reports cleanup; preserve the primary result.


@contextmanager
def workspace(job, log):
    # Unique per attempt: never adopt/delete a pre-existing output or legacy folder.
    directory = Path(tempfile.mkdtemp(prefix='.ls-temp-' + job['id'] + '-', dir=Path(job['output']).parent))
    try:
        yield directory
    finally:
        cleanup(directory, job, log)
