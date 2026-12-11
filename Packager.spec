# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import sys
project = Path(SPECPATH)
a = Analysis([str(project/'src'/'app.py')], pathex=[str(project/'src')],
             binaries=[], datas=[(str(project/'src'/'assets'), 'assets')], hiddenimports=['PIL._tkinter_finder','lz4.block'], hookspath=[], hooksconfig={},
             runtime_hooks=[], excludes=['numpy','scipy','matplotlib','pandas','pytest'],
             noarchive=False, optimize=0)
# Windows 10/11 supplies the Universal CRT/API-set DLLs. Do not collect copies
# accidentally discovered in unrelated PATH directories on the build machine.
a.binaries = [item for item in a.binaries
              if not Path(item[0]).name.lower().startswith('api-ms-win-')
              and Path(item[0]).name.lower() != 'ucrtbase.dll']
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name='NSP-Box',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=False, disable_windowed_traceback=False,
          icon=str(project/'app.ico') if sys.platform=='win32' and (project/'app.ico').exists() else None)
