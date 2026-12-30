"""Synthetic round-trip checks for NSP extraction (no real games or keys)."""
from pathlib import Path
import hashlib
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zstandard

sys.path.insert(0, str(Path(__file__).parent / 'src'))
import container_format as fmt
import nup_format
import nsp_extract as nx
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


TITLE = 0x0100abc123450000
HEADER_KEY = bytes((i * 7 + 3) & 0xff for i in range(32))
CONTENT_KEY = bytes((i * 11 + 5) & 0xff for i in range(16))


def xts_encrypt(key, buf, off, length, first_sector):
    """Inverse of nsp_extract.xts_decrypt, for building test fixtures only."""
    def enc(k, data):
        c = Cipher(algorithms.AES(k), modes.ECB()).encryptor()
        return c.update(data) + c.finalize()
    for s in range(length // 0x200):
        tweak = bytearray(16)
        tweak[8:] = (first_sector + s).to_bytes(8, 'big')
        t = bytearray(enc(key[16:], bytes(tweak)))
        pos = off + s * 0x200
        for j in range(0, 0x200, 16):
            p = pos + j
            y = enc(key[:16], bytes(buf[p + k] ^ t[k] for k in range(16)))
            for k in range(16):
                buf[p + k] = y[k] ^ t[k]
            carry = 0
            for k in range(16):
                high = t[k] >> 7
                t[k] = ((t[k] << 1) | carry) & 0xff
                carry = high
            if carry:
                t[0] ^= 0x87
    return buf


def snapshot(root):
    exefs = root / 'exefs'; exefs.mkdir()
    (exefs / 'main').write_bytes(b'EXEFS-MAIN-CONTENT' * 8)
    npdm = bytearray(0x100)
    npdm[0:4] = b'META'
    struct.pack_into('<II', npdm, 0x70, 0x80, 0x30)
    npdm[0x80:0x84] = b'ACI0'
    struct.pack_into('<Q', npdm, 0x90, TITLE)
    (exefs / 'main.npdm').write_bytes(npdm)
    romfs = root / 'romfs'; (romfs / 'dir').mkdir(parents=True)
    (romfs / 'one.bin').write_bytes(bytes(range(256)) * 4)
    (romfs / 'dir' / 'two.bin').write_bytes(b'romfs-data' * 100)
    control = root / 'control'; control.mkdir()
    nacp = bytearray(0x4000)
    nacp[0:6] = b'MyGame'
    nacp[0x3060:0x3065] = b'1.0.0'
    (control / 'control.nacp').write_bytes(nacp)
    return exefs, romfs, control


def _retailize(entries, root):
    """Encrypt [(name, fmt NCA blob)] retail-style; return ([(name, bytes)], prod.keys path)."""
    prod = root / 'prod.keys'
    prod.write_text('header_key = ' + HEADER_KEY.hex() + '\n'
                    'key_area_key_application_00 = ' + CONTENT_KEY.hex() + '\n', encoding='utf-8')

    ncabs = []
    for name, blob in entries:
        raw = bytearray(b''.join(blob.chunks(1 << 20)))
        hdr = bytearray(raw[:0xc00])
        body = bytearray(raw[0xc00:])
        key_area = bytearray(0x40)
        key_area[0x20:0x30] = CONTENT_KEY
        c = Cipher(algorithms.AES(CONTENT_KEY), modes.ECB()).encryptor()
        hdr[0x300:0x340] = c.update(bytes(key_area)) + c.finalize()
        uppers = []
        for i in range(4):
            start = nx.u32(hdr, 0x240 + i * 16) * 0x200
            end = nx.u32(hdr, 0x244 + i * 16) * 0x200
            if start == end:
                continue
            fsh = 0x400 + i * 0x200
            hdr[fsh + 4] = 3  # AES-CTR
            upper = bytes((i * 17 + j) & 0xff for j in range(8))
            uppers.append((start, end, upper))
            hdr[fsh + 0x140:fsh + 0x148] = upper[::-1]
        for start, end, upper in uppers:
            for p in range(start, end, nx.CHUNK):
                piece = bytes(body[p - 0xc00:p - 0xc00 + min(nx.CHUNK, end - p)])
                body[p - 0xc00:p - 0xc00 + len(piece)] = nx.ctr_bytes(CONTENT_KEY, upper, p, piece)
        xts_encrypt(HEADER_KEY, hdr, 0, 0x400, 0)
        xts_encrypt(HEADER_KEY, hdr, 0x400, 0x800, 2)
        ncabs.append((name, bytes(hdr) + bytes(body)))
    return ncabs, prod


def encrypted_nsp(root):
    """Build a synthetic retail-style NSP: XTS header, CTR sections, key-area key."""
    exefs, romfs, control = snapshot(root)
    program = fmt.nca([fmt.pfs_section(fmt.filesystem([(p.name, p) for p in sorted(exefs.iterdir())])),
                       fmt.romfs_section(fmt.romfs(romfs, []))], TITLE, 0)
    ctrl = fmt.nca([fmt.romfs_section(fmt.romfs(control, []))], TITLE, 2)
    entries = []
    for blob in (program, ctrl):
        entries.append((blob.digest()[:16].hex() + '.nca', blob))

    ncabs, prod = _retailize(entries, root)
    nsp = root / 'encrypted.nsp'
    nsp.write_bytes(b''.join(fmt.package([(n, b) for n, b in ncabs]).chunks(1 << 20)))
    return nsp, exefs, romfs, prod


DLC_TITLE = TITLE + 0x1001


def encrypted_dlc_nsp(root):
    """Build a synthetic retail DLC NSP: Data NCA (RomFS) + Meta NCA (AddOnContent CNMT)."""
    romfs = root / 'dlcromfs'; (romfs / 'sub').mkdir(parents=True)
    (romfs / 'costume.bin').write_bytes(b'dlc-content' * 300)
    (romfs / 'sub' / 'extra.txt').write_bytes(b'extra' * 40)
    data = fmt.nca([fmt.romfs_section(fmt.romfs(romfs, []))], DLC_TITLE, 4)
    digest = data.digest()
    cnmt = bytearray(0x20)
    struct.pack_into('<QIBBHHH', cnmt, 0, DLC_TITLE, 0, 0x82, 0, 0x18, 1, 0)
    cnmt += struct.pack('<QIB3xQ', TITLE, 0, 0, 0)
    cnmt += digest + digest[:16] + data.size.to_bytes(6, 'little') + bytes([2, 0])
    cnmt += fmt.sha(cnmt)
    meta = fmt.nca([fmt.pfs_section(fmt.filesystem(
        [(f'AddOnContent_{DLC_TITLE:016x}.cnmt', bytes(cnmt))]))], DLC_TITLE, 1)
    entries = [(digest[:16].hex() + '.nca', data),
               (meta.digest()[:16].hex() + '.cnmt.nca', meta)]
    ncabs, prod = _retailize(entries, root)
    nsp = root / 'dlc.nsp'
    nsp.write_bytes(b''.join(fmt.package([(n, b) for n, b in ncabs]).chunks(1 << 20)))
    return nsp, romfs, prod


def nsz_from_nsp(nsp, prod, block=False):
    """Build a block-free NSZ from an encrypted NSP for round-trip tests."""
    keys = nx.Keys.load(prod)
    container = nx.Container(nsp)
    entries = []
    try:
        for nca in container.ncas(keys):
            head = bytearray(nca.source.read(0, 0x4000))
            records = bytearray()
            stream = bytearray()
            sections = [s for s in nca.sections if s.exists]
            for s in sections:
                plain = nca.open_section(s).read(0, s.size)
                records += struct.pack('<QQQQ', s.start, s.size, 3, 0)
                records += nca.content_key() + nca._upper(s) + bytes(8)
                stream += plain
            meta = b'NCZSECTN' + struct.pack('<Q', len(sections)) + bytes(records)
            if block:
                size = 1 << 14
                parts = [bytes(stream)[i:i + size] for i in range(0, len(stream), size)]
                packed = [zstandard.ZstdCompressor().compress(p) for p in parts]
                meta += (b'NCZBLOCK' + bytes([0, 0, 0, 14]) + struct.pack('<IQ', len(parts), len(stream))
                         + b''.join(struct.pack('<I', len(p)) for p in packed))
                payload = b''.join(packed)
            else:
                payload = zstandard.ZstdCompressor().compress(bytes(stream))
            ncz = bytes(head) + meta + payload
            entries.append((Path(nca.name).stem + '.ncz', ncz))
    finally:
        container.close()
    path = nsp.with_suffix('.nsz')
    path.write_bytes(b''.join(fmt.filesystem(entries).chunks(1 << 20)))
    return path


def plaintext_nsp(root):
    exefs, romfs, control = snapshot(root)
    program = fmt.nca([fmt.pfs_section(fmt.filesystem([(p.name, p) for p in sorted(exefs.iterdir())])),
                       fmt.romfs_section(fmt.romfs(romfs, []))], TITLE, 0)
    ctrl = fmt.nca([fmt.romfs_section(fmt.romfs(control, []))], TITLE, 2)
    entries = []
    for blob, ctype in ((program, 1), (ctrl, 3)):
        digest = blob.digest()
        entries.append((digest[:16].hex() + '.nca', blob))
    path = root / 'game.nsp'
    path.write_bytes(b''.join(fmt.package(entries).chunks(1 << 20)))
    return path, exefs, romfs


class BytesSource(nx.Source):
    def __init__(self, data):
        super().__init__(len(data))
        self.data = data

    def read(self, pos, size):
        return self.data[pos:pos + size]


class PatchTests(unittest.TestCase):
    def test_relocation_tree(self):
        node = bytearray(0x8000)  # offset table + one relocation bucket
        struct.pack_into('<I', node, 0x4004, 2)
        struct.pack_into('<QQI', node, 0x4010, 0, 0, 0)
        struct.pack_into('<QQI', node, 0x4024, 16, 0, 1)
        entries = nx.Nca._read_tree(BytesSource(bytes(node)), 0, len(node), 20, 2)
        self.assertEqual([nx.u64(e, 0) for e in entries], [0, 16])
        self.assertEqual([nx.u32(e, 16) for e in entries], [0, 1])

    def test_patched_source_selects_base_and_patch(self):
        patched = nx.PatchedSource([0, 16], [0, 0], [0, 1],
                                   BytesSource(b'A' * 16), BytesSource(b'B' * 16), 32)
        self.assertEqual(patched.read(0, 32), b'A' * 16 + b'B' * 16)
        self.assertEqual(patched.read(8, 16), b'A' * 8 + b'B' * 8)


class PlaintextTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nsp, exefs, romfs = plaintext_nsp(root)
            out = root / 'extracted'
            result = nx.extract(nsp, out)
            self.assertEqual(result['title_id'], f'{TITLE:016X}')
            game = out / result['title_id']
            for src in exefs.iterdir():
                self.assertEqual((game / 'exefs' / src.name).read_bytes(), src.read_bytes())
            for src in romfs.rglob('*'):
                if src.is_file():
                    rel = src.relative_to(romfs)
                    self.assertEqual((game / 'romfs' / rel).read_bytes(), src.read_bytes())
            self.assertEqual((game / 'control' / 'control.nacp').stat().st_size, 0x4000)
            self.assertIn('MyGame', (game / 'info.txt').read_text())

    def test_encrypted_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nsp, exefs, romfs, prod = encrypted_nsp(root)
            out = root / 'extracted'
            result = nx.extract(nsp, out, prod_keys=prod)
            self.assertEqual(result['title_id'], f'{TITLE:016X}')
            game = out / result['title_id']
            for src in exefs.iterdir():
                self.assertEqual((game / 'exefs' / src.name).read_bytes(), src.read_bytes())
            for src in romfs.rglob('*'):
                if src.is_file():
                    self.assertEqual((game / 'romfs' / src.relative_to(romfs)).read_bytes(), src.read_bytes())
            self.assertIn('MyGame', (game / 'info.txt').read_text())

    def test_cancel_stops_work_and_removes_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nsp, _, _ = plaintext_nsp(root)
            out = root / 'out'
            event = threading.Event()

            def notify(stage, value):
                if stage.startswith('Extracting files'):
                    event.set()

            with self.assertRaises(InterruptedError):
                nx.extract(nsp, out, notify=notify, cancel=event)
            self.assertFalse(out.exists())
            self.assertFalse(list(root.glob('.nsp-extract-*')))

    def test_encrypted_nsp_to_nup(self):
        import nup_tools
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nsp, _, _, prod = encrypted_nsp(root)
            out = root / 'game.nup'
            result = nx.nsp_to_nup(nsp, out, prod_keys=prod)
            self.assertEqual(Path(result['output']), out)
            self.assertTrue(out.is_file())
            with nup_format.Archive(out) as archive:
                self.assertTrue(archive.files)
                self.assertTrue(all(f[5] == 0 and f[1] == f[3] for f in archive.files))
            info = nup_tools.inspect(out)
            self.assertEqual(info['packages'], 1)
            self.assertEqual(info['packages_info'][0]['title_id'], f'{TITLE:016X}')
            nup_tools.extract(out, root / 'check')
            check = root / 'check' / 'base'
            self.assertEqual((check / 'exefs' / 'main').read_bytes(), b'EXEFS-MAIN-CONTENT' * 8)
            self.assertEqual((check / 'romfs' / 'dir' / 'two.bin').read_bytes(), b'romfs-data' * 100)
            self.assertFalse(list(root.glob('.nsp2nup-*')))

    def test_nsz_to_nsp_and_nup(self):
        import nup_tools
        import verify_format as vf
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nsp, exefs, romfs, prod = encrypted_nsp(root)
            nsz = nsz_from_nsp(nsp, prod)
            out_nsp = root / 'from-nsz.nsp'
            nx.nsp_to_nsp(nsz, out_nsp, prod_keys=prod)
            parts = vf.partition(out_nsp.read_bytes())
            program = next(v for v in parts.values() if len(v) >= 0xc00 and v[0x205] == 0)
            _, _, sections = vf.nca_sections(program)
            packed = vf.partition(next(b for k, b in sections if k == 'pfs'))
            self.assertEqual(bytes(packed['main']), (exefs / 'main').read_bytes())

            out_nup = root / 'from-nsz.nup'
            nx.nsp_to_nup(nsz, out_nup, prod_keys=prod)
            nup_tools.extract(out_nup, root / 'check')
            self.assertEqual((root / 'check' / 'base' / 'romfs' / 'dir' / 'two.bin').read_bytes(),
                             (romfs / 'dir' / 'two.bin').read_bytes())

    def test_nsp_to_nup_skip_verify_and_cli_flag(self):
        import nup_format
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nsp, _, _, prod = encrypted_nsp(root)
            out1 = root / 'api-skip.nup'
            with patch.object(nup_format.Archive, 'verify', side_effect=AssertionError('verify must not run')):
                res1 = nx.nsp_to_nup(nsp, out1, prod_keys=prod, verify=False)
            self.assertFalse(res1['verified'])
            with nup_format.Archive(out1) as arch:
                self.assertTrue(arch.verify()['verified'])

            out2 = root / 'cli-skip.nup'
            with patch.object(nup_format.Archive, 'verify', side_effect=AssertionError('verify must not run')):
                rc = nx.cli_main(['--input', str(nsp), '--output', str(out2),
                                  '--prod-keys', str(prod), '--to-nup', '--skip-verify'])
            self.assertEqual(rc, 0)
            self.assertEqual(out1.read_bytes(), out2.read_bytes())

    def test_ncz_spool_uses_output_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nsp, _, _, prod = encrypted_nsp(root)
            nsz = nsz_from_nsp(nsp, prod)
            seen = []
            real = tempfile.SpooledTemporaryFile

            def tracked(*args, **kwargs):
                seen.append(kwargs.get('dir'))
                return real(*args, **kwargs)

            with patch('nsp_extract.tempfile.SpooledTemporaryFile', side_effect=tracked):
                nx.nsp_to_nsp(nsz, root / 'spool.nsp', prod_keys=prod)
            self.assertIn(str(root), seen)

    def test_ncz_spool_falls_back_when_output_dir_refuses_temp_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fallback = root / 'cache'
            fallback.mkdir()
            old_spool = nx._SPOOL_DIR
            old_temp = tempfile.tempdir
            nx._SPOOL_DIR = str(root)
            tempfile.tempdir = str(fallback)
            try:
                with patch('tempfile.NamedTemporaryFile', side_effect=PermissionError('O_EXCL refused')):
                    self.assertEqual(nx.NczSource._pick_spool_dir(), str(fallback))
            finally:
                nx._SPOOL_DIR = old_spool
                tempfile.tempdir = old_temp

    def test_ncz_spool_bounds_decompression_chunk_size(self):
        import zstandard
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_size = 24 * 1024 * 1024  # Highly compressible (> 4 MiB chunk cap)
            packed = zstandard.ZstdCompressor(level=3).compress(b'\0' * raw_size)
            header = bytearray(0x4000)
            ncz = bytearray(header)
            ncz += b'NCZSECTN' + struct.pack('<Q', 1)
            ncz += struct.pack('<QQQQ', 0x4000, raw_size, 1, 0) + bytes(32)
            ncz += packed
            src = BytesSource(bytes(ncz))
            view = nx.NczSource(src)
            writes = []
            real_spool = tempfile.SpooledTemporaryFile

            def tracked(*args, **kwargs):
                sp = real_spool(*args, **kwargs)
                orig_write = sp.write

                def rec(data):
                    writes.append(len(data))
                    return orig_write(data)

                sp.write = rec
                return sp

            old_spool = nx._SPOOL_DIR
            nx._SPOOL_DIR = str(root)
            try:
                with patch('nsp_extract.tempfile.SpooledTemporaryFile', side_effect=tracked):
                    data = view._spooled()
                    self.assertEqual(sum(writes), raw_size)
                    self.assertTrue(writes and max(writes) <= 4 * 1024 * 1024,
                                    f'unbounded spool write: max={max(writes) if writes else 0}')
                    data.close()
            finally:
                nx._SPOOL_DIR = old_spool

    def test_pick_spool_dir_override_and_auto_ssd_cache(self):
        from types import SimpleNamespace
        import os
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hdd = root / 'hdd'
            override = root / 'override'
            cache_home = root / 'cache_home'
            hdd.mkdir()
            override.mkdir()
            cache_home.mkdir()
            old_spool = nx._SPOOL_DIR
            nx._SPOOL_DIR = str(hdd)
            needed = 100 * 1024 * 1024
            try:
                # Explicit override wins when free space >= needed + 256 MiB.
                with patch.dict(os.environ, {'NSPBOX_SPOOL_DIR': str(override), 'XDG_CACHE_HOME': str(cache_home)}), \
                     patch.object(nx.shutil, 'disk_usage', return_value=SimpleNamespace(free=10 * 1024**3)):
                    self.assertEqual(nx.NczSource._pick_spool_dir(needed), str(override))

                # Explicit override rejected when free space < needed + 256 MiB.
                def usage_tight_override(p):
                    return SimpleNamespace(free=(200 * 1024**2) if str(p) == str(override) else (10 * 1024**3))
                with patch.dict(os.environ, {'NSPBOX_SPOOL_DIR': str(override), 'XDG_CACHE_HOME': str(cache_home)}), \
                     patch.object(nx.shutil, 'disk_usage', side_effect=usage_tight_override), \
                     patch.object(nx, '_is_rotational', return_value=False):
                    self.assertEqual(nx.NczSource._pick_spool_dir(needed), str(hdd))

                # Auto SSD cache chosen when output is rotational, cache is non-rotational, non-tmpfs, >= needed + 4 GiB.
                def fake_rot(p):
                    return True if str(p) == str(hdd) else False
                expected_cache = str(cache_home / 'nsp-box' / 'spool')
                with patch.dict(os.environ, {'XDG_CACHE_HOME': str(cache_home)}, clear=False):
                    os.environ.pop('NSPBOX_SPOOL_DIR', None)
                    with patch.object(nx, '_is_rotational', side_effect=fake_rot), \
                         patch.object(nx, '_is_tmpfs', return_value=False), \
                         patch.object(nx.shutil, 'disk_usage', return_value=SimpleNamespace(free=5 * 1024**3)):
                        self.assertEqual(nx.NczSource._pick_spool_dir(needed), expected_cache)

                    # tmpfs cache is rejected -> falls back to output dir.
                    with patch.object(nx, '_is_rotational', side_effect=fake_rot), \
                         patch.object(nx, '_is_tmpfs', return_value=True), \
                         patch.object(nx.shutil, 'disk_usage', return_value=SimpleNamespace(free=10 * 1024**3)):
                        self.assertEqual(nx.NczSource._pick_spool_dir(needed), str(hdd))

                    # Insufficient cache space (< needed + 4 GiB) -> falls back to output dir.
                    def usage_tight_cache(p):
                        if str(p).startswith(str(cache_home)):
                            return SimpleNamespace(free=3 * 1024**3)
                        return SimpleNamespace(free=10 * 1024**3)
                    with patch.object(nx, '_is_rotational', side_effect=fake_rot), \
                         patch.object(nx, '_is_tmpfs', return_value=False), \
                         patch.object(nx.shutil, 'disk_usage', side_effect=usage_tight_cache):
                        self.assertEqual(nx.NczSource._pick_spool_dir(needed), str(hdd))
            finally:
                nx._SPOOL_DIR = old_spool

    def test_ncz_spool_uses_max_size_1_above_threshold(self):
        import zstandard
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_size = 65 * 1024 * 1024
            packed = zstandard.ZstdCompressor(level=1).compress(b'Z' * raw_size)
            ncz = bytearray(0x4000)
            ncz += b'NCZSECTN' + struct.pack('<Q', 1)
            ncz += struct.pack('<QQQQ', 0x4000, raw_size, 1, 0) + bytes(32)
            ncz += packed
            view = nx.NczSource(BytesSource(bytes(ncz)))
            seen = []
            real_spool = tempfile.SpooledTemporaryFile

            def tracked(*args, **kwargs):
                seen.append(kwargs.get('max_size'))
                return real_spool(*args, **kwargs)

            old_spool = nx._SPOOL_DIR
            nx._SPOOL_DIR = str(root)
            try:
                with patch('nsp_extract.tempfile.SpooledTemporaryFile', side_effect=tracked), \
                     patch.object(nx, '_is_rotational', return_value=False):
                    sp = view._spooled()
                    try:
                        self.assertEqual(seen, [1])
                        sp.seek(0)
                        self.assertEqual(sp.read(16), b'Z' * 16)
                        sp.seek(raw_size - 16)
                        self.assertEqual(sp.read(16), b'Z' * 16)
                    finally:
                        sp.close()
            finally:
                nx._SPOOL_DIR = old_spool

    def _retail_offset_nsz(self, root, block=False):
        """Build a synthetic encrypted NCA wrapped as NCZ with a CTR section at >= 0x4000."""
        import os, zstandard
        nsp, _, _, prod = encrypted_nsp(root)
        keys = nx.Keys.load(prod)
        container = nx.Container(nsp)
        try:
            program = next(n for n in container.ncas(keys) if n.content_type == nx.Nca.PROGRAM)
            key = program.content_key()
            base_sec = program.section(nx.Nca.ROMFS)
            upper = program._upper(base_sec)
            sec_start = 0x4000
            plain = (bytes(range(256)) * 64 + os.urandom(256))[:0x4000] * 4 + bytes(0x2000)
            sec_end = sec_start + len(plain)
            # Build a fake plaintext NCA header (magic NCA3 at 0x200) with section 0 at [0x4000, sec_end).
            head = bytearray(0x4000)
            head[0x200:0x204] = b'NCA3'
            head[0x205] = nx.Nca.PROGRAM
            struct.pack_into('<Q', head, 0x208, sec_end)
            struct.pack_into('<Q', head, 0x210, TITLE)
            struct.pack_into('<II', head, 0x240, sec_start // 0x200, sec_end // 0x200)
            head[0x402] = nx.Nca.ROMFS
            head[0x403] = 3
            head[0x404] = nx.Nca.ENC_CTR
            head[0x540:0x548] = upper[::-1]
            meta = b'NCZSECTN' + struct.pack('<Q', 1)
            meta += struct.pack('<QQQQ', sec_start, len(plain), 3, 0) + key + upper + bytes(8)
            if block:
                bsize = 1 << 14
                parts = [plain[i:i + bsize] for i in range(0, len(plain), bsize)]
                packed = []
                for p in parts:
                    comp = zstandard.ZstdCompressor().compress(p)
                    packed.append(comp if len(comp) < len(p) else p)
                meta += (b'NCZBLOCK' + bytes([0, 0, 0, 14]) + struct.pack('<IQ', len(parts), len(plain))
                         + b''.join(struct.pack('<I', len(p)) for p in packed))
                payload = b''.join(packed)
            else:
                payload = zstandard.ZstdCompressor().compress(plain)
            ncz_src = nx.NczSource(BytesSource(bytes(head) + meta + payload))
            nca = nx.Nca(ncz_src, keys, 'program.ncz')
            nca._content_key = key
            return nca, nca.sections[0], plain
        finally:
            container.close()

    def test_ncz_ctr_bypass_matches_ctrsource_and_skips_ctr_bytes(self):
        for block in (False, True):
            with self.subTest(block=block), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                nca, sec, expected = self._retail_offset_nsz(root, block=block)
                self.assertIsInstance(nca.source, nx.NczSource)
                with patch('nsp_extract.ctr_bytes', side_effect=AssertionError('ctr_bytes should be bypassed')):
                    fast = nca.open_section(sec)
                    self.assertIsInstance(fast, nx._NczPlainSlice)
                    fast_bytes = fast.read(0, sec.size)
                raw_ctr = nx.CtrSource(
                    nca.source.slice(sec.start, sec.size),
                    nca.content_key(),
                    nca._upper(sec),
                    sec.start,
                )
                self.assertEqual(fast_bytes, expected)
                self.assertEqual(fast_bytes, raw_ctr.read(0, sec.size))
                if nca.source._spool is not None:
                    nca.source._spool.close()

    def test_ncz_ctr_bypass_falls_back_on_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nca, sec, expected = self._retail_offset_nsz(root, block=False)
            ncz_sec = nca.source.sections[0]
            # Section starting inside the 0x4000 raw header must fall back.
            orig_start = sec.start
            sec.start = 0x1000
            try:
                self.assertIsInstance(nca.open_section(sec), nx.CtrSource)
            finally:
                sec.start = orig_start
            # Mismatched counter upper bytes -> must fall back to CtrSource.
            orig_counter = ncz_sec.counter
            ncz_sec.counter = bytes([orig_counter[0] ^ 0xff]) + orig_counter[1:]
            try:
                self.assertIsInstance(nca.open_section(sec), nx.CtrSource)
            finally:
                ncz_sec.counter = orig_counter
            # Mismatched key -> must fall back to CtrSource.
            orig_key = ncz_sec.key
            ncz_sec.key = bytes([orig_key[0] ^ 0xff]) + orig_key[1:]
            try:
                self.assertIsInstance(nca.open_section(sec), nx.CtrSource)
            finally:
                ncz_sec.key = orig_key
            # Non-CTR NCZ section type -> must fall back to CtrSource.
            orig_ct = ncz_sec.crypto_type
            ncz_sec.crypto_type = 1
            try:
                self.assertIsInstance(nca.open_section(sec), nx.CtrSource)
            finally:
                ncz_sec.crypto_type = orig_ct
            # Coverage gap inside section -> must fall back to CtrSource.
            orig_size = ncz_sec.size
            ncz_sec.size = max(1, orig_size - 16)
            try:
                self.assertIsInstance(nca.open_section(sec), nx.CtrSource)
            finally:
                ncz_sec.size = orig_size
            # Restored state uses fast path again and returns exact plaintext.
            fast = nca.open_section(sec)
            self.assertIsInstance(fast, nx._NczPlainSlice)
            self.assertEqual(fast.read(0, sec.size), expected)
            if nca.source._spool is not None:
                nca.source._spool.close()

    def test_trace_mem_noop_and_logs_when_enabled(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / 'mem.log'
            with patch.dict(os.environ, {'NSPBOX_TRACE_MEM_LOG': str(log)}, clear=False):
                os.environ.pop('NSPBOX_TRACE_MEM', None)
                nx.trace_mem('disabled-stage')
                self.assertFalse(log.exists())
            with patch.dict(os.environ, {'NSPBOX_TRACE_MEM': '1', 'NSPBOX_TRACE_MEM_LOG': str(log)}):
                nx.trace_mem('enabled-stage', 'detail=ok')
            text = log.read_text(encoding='utf-8')
            self.assertIn('MEM enabled-stage:', text)
            self.assertIn('detail=ok', text)
            if Path('/proc/self/status').exists():
                self.assertIn('VmRSS=', text)

    def test_block_nsz_to_nsp(self):
        import verify_format as vf
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nsp, exefs, _, prod = encrypted_nsp(root)
            nsz = nsz_from_nsp(nsp, prod, block=True)
            out = root / 'blocked.nsp'
            nx.nsp_to_nsp(nsz, out, prod_keys=prod)
            parts = vf.partition(out.read_bytes())
            program = next(v for v in parts.values() if len(v) >= 0xc00 and v[0x205] == 0)
            _, _, sections = vf.nca_sections(program)
            packed = vf.partition(next(b for k, b in sections if k == 'pfs'))
            self.assertEqual(bytes(packed['main']), (exefs / 'main').read_bytes())

    def test_cancel_during_nsz_decompression(self):
        """A cancel request must interrupt NCZ decompression, not wait for it to finish."""
        for block in (False, True):
            with self.subTest(block=block), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                nsp, _, _, prod = encrypted_nsp(root)
                nsz = nsz_from_nsp(nsp, prod, block=block)
                event = threading.Event()
                state = {'finished': False}
                name = '_block' if block else '_spooled'
                original = getattr(nx.NczSource, name)
                if block:
                    def patched(self, index, _o=original, _e=event, _s=state):
                        _e.set()
                        value = _o(self, index)
                        _s['finished'] = True
                        return value
                else:
                    def patched(self, _o=original, _e=event, _s=state):
                        _e.set()
                        value = _o(self)
                        _s['finished'] = True
                        return value
                out = root / 'cancelled.nup'
                with patch.object(nx.NczSource, name, patched):
                    with self.assertRaises(InterruptedError):
                        nx.nsp_to_nup(nsz, out, prod_keys=prod, cancel=event)
                self.assertFalse(state['finished'], 'cancel ignored during NCZ decompression')
                self.assertFalse(out.exists())

    def test_encrypted_nsp_to_nsp(self):
        import verify_format as vf
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nsp, exefs, romfs, prod = encrypted_nsp(root)
            out = root / 'game.nsp'
            result = nx.nsp_to_nsp(nsp, out, prod_keys=prod)
            self.assertEqual(Path(result['output']), out)
            parts = vf.partition(out.read_bytes())
            program = next(v for v in parts.values() if len(v) >= 0xc00 and v[0x205] == 0)
            _, _, sections = vf.nca_sections(program)
            packed_exefs = vf.partition(next(b for k, b in sections if k == 'pfs'))
            packed_romfs = vf.romfs_files(next(b for k, b in sections if k == 'romfs'))
            self.assertEqual(bytes(packed_exefs['main']), (exefs / 'main').read_bytes())
            self.assertEqual(bytes(packed_romfs['dir/two.bin']), (romfs / 'dir' / 'two.bin').read_bytes())
            self.assertFalse(list(root.glob('*.partial')))

    def test_cancel_before_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nsp, _, _ = plaintext_nsp(root)
            event = threading.Event()
            event.set()
            with self.assertRaises(InterruptedError):
                nx.extract(nsp, root / 'out', cancel=event)
            self.assertFalse((root / 'out').exists())

    def test_encrypted_header_rejects_missing_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = bytearray(root.joinpath('fake.nsp').read_bytes() if False else b'\0' * 0xc00)
            data[0x200:0x204] = b'XXXX'
            p = root / 'fake.nca'
            p.write_bytes(data)
            with self.assertRaises(nx.ExtractError):
                nx.extract(p, root / 'out')


class CompressedLevelTests(unittest.TestCase):
    """Compressed NCA levels expose a decompressed, virtual data source."""

    def test_compressed_source(self):
        packed = bytes([0xf0, 0x01]) + b'B' * 16  # one raw LZ4 literal run
        data = bytearray(0x8000)
        struct.pack_into('<Q', data, 8, 0x30)  # decompressed size
        node = 0x4000
        struct.pack_into('<I', data, node + 4, 3)
        entries = ((0, 0, 0, 0xffffffff), (0x10, 0x10, 3, len(packed)), (0x20, 0, 1, 0))
        for i, (virt, phys, kind, size) in enumerate(entries):
            at = node + 16 + i * 24
            struct.pack_into('<QQ', data, at, virt, phys)
            data[at + 16] = kind
            struct.pack_into('<I', data, at + 20, size)
        data[0x10:0x10 + len(packed)] = packed

        class Fake(nx.Source):
            def __init__(self, buf):
                super().__init__(len(buf))
                self.buf = bytes(buf)

            def read(self, pos, size):
                return self.buf[pos:pos + size]

        info = struct.pack('<QQ4sIII', 0, len(data), b'BKTR', 1, 3, 0)
        source = nx.CompressedSource(Fake(data), info)
        self.assertEqual(source.size, 0x30)
        self.assertEqual(source.read(0, 0x30), bytes(data[:16]) + b'B' * 16 + bytes(16))
        self.assertEqual(source.read(0x20, 8), bytes(8))
        with self.assertRaises(nx.ExtractError):
            source.read(0x2f, 2)


class SparseLevelTests(unittest.TestCase):
    """Sparse NCAs pack the stored pieces at the end of the file and map them to virtual
    offsets with a BKTR table; the table and the pieces use different CTR generations."""

    def test_sparse_section_reads_virtual_ranges(self):
        upper = bytes(8)   # plain upper counter; the table replaces its generation field
        sparse_upper = bytes(4) + (1 << 16).to_bytes(4, 'big')
        start, phys_start, table_off, table_size = 0x1000, 0x1000, 0x2000, 0x8000
        table_abs = phys_start + table_off
        plain = bytearray(table_size)
        struct.pack_into('<IIQ', plain, 0, 0, 1, 0x30)   # L1: node index, node count, virtual size
        struct.pack_into('<IIQ', plain, 0x4000, 0, 3, 0x30)   # the entry node holds 3 entries
        for i, (virt, phys, store) in enumerate(((0, 0, 0), (0x10, 0, 1), (0x20, 0x10, 0))):
            at = 0x4000 + 16 + i * 0x14
            struct.pack_into('<QQI', plain, at, virt, phys, store)

        nca = bytearray(phys_start + table_off + table_size)
        nca[table_abs:] = nx.ctr_bytes(CONTENT_KEY, sparse_upper, table_abs, bytes(plain))
        for off, data in ((0, b'A' * 0x10), (0x10, b'B' * 0x10)):
            at = phys_start + off
            nca[at:at + 0x10] = nx.ctr_bytes(CONTENT_KEY, upper, start + (0 if off == 0 else 0x20), data)

        class Fake(nx.Source):
            def __init__(self, buf):
                super().__init__(len(buf))
                self.buf = bytes(buf)

            def read(self, pos, size):
                return self.buf[pos:pos + size]

        info = bytearray(0x30)
        struct.pack_into('<QQ', info, 0, table_off, table_size)
        info[0x10:0x14] = b'BKTR'
        struct.pack_into('<I', info, 0x18, 3)
        struct.pack_into('<Q', info, 0x20, phys_start)
        struct.pack_into('<H', info, 0x28, 1)

        n = nx.Nca.__new__(nx.Nca)
        n.name, n.source, n._content_key = 'sparse.nca', Fake(nca), CONTENT_KEY
        header = bytearray(0x200)
        header[4] = 3   # AES-CTR
        section = nx.Section(1, start, start + 0x30, bytes(header))
        view = n._sparse_view(section, bytes(info))
        self.assertEqual(view.size, 0x30)
        self.assertEqual(view.read(0, 0x30), b'A' * 0x10 + bytes(0x10) + b'B' * 0x10)
        self.assertEqual(view.read(0x18, 8), bytes(8))

    def test_empty_sparse_table_is_all_zeros(self):
        info = bytearray(0x30)
        info[0x10:0x14] = b'BKTR'
        struct.pack_into('<H', info, 0x28, 1)
        n = nx.Nca.__new__(nx.Nca)
        n.name = 'sparse.nca'
        header = bytearray(0x200)
        section = nx.Section(0, 0x1000, 0x1100, bytes(header))
        view = n._sparse_view(section, bytes(info))
        self.assertIsInstance(view, nx.ZeroSource)
        self.assertEqual(view.read(0, 0x100), bytes(0x100))


class DlcOnlyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.nsp, self.romfs, self.prod = encrypted_dlc_nsp(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_probe_classifies_addon_and_game(self):
        info = nx.probe_container(str(self.nsp), prod_keys=str(self.prod))
        self.assertEqual(info['kind'], 'addon')
        self.assertEqual(info['title_id'], DLC_TITLE)
        self.assertEqual(info['app_id'], TITLE)
        # The synthetic game fixture has no Meta NCA (extract does not need one):
        # probing it fails cleanly instead of guessing a kind.
        game_dir = self.root / 'game'; game_dir.mkdir()
        game, _, _, prod = encrypted_nsp(game_dir)
        with self.assertRaises(nx.ExtractError):
            nx.probe_container(str(game), prod_keys=str(prod))

    def test_extract_dlc_folder_layout(self):
        out = self.root / 'out'
        result = nx.extract_dlc([str(self.nsp)], str(out), prod_keys=str(self.prod))
        self.assertEqual(result['dlcs'][0]['title_id'], f'{DLC_TITLE:016X}')
        got = out / f'dlc/{DLC_TITLE:016X}/0/romfs'
        self.assertEqual((got / 'costume.bin').read_bytes(), (self.romfs / 'costume.bin').read_bytes())
        self.assertEqual((got / 'sub' / 'extra.txt').read_bytes(), (self.romfs / 'sub' / 'extra.txt').read_bytes())

    def test_nup_dlc_has_only_addon_package(self):
        out = self.root / 'dlc.nup'
        result = nx.nsp_to_nup_dlc([str(self.nsp)], str(out), prod_keys=str(self.prod))
        self.assertEqual(result['dlcs'][0]['title_id'], f'{DLC_TITLE:016X}')
        with nup_format.Archive(str(out)) as reader:
            self.assertEqual(len(reader.packages), 1)
            pkg = reader.packages[0]
            self.assertEqual(pkg.kind, 2)
            self.assertIn('romfs/costume.bin', pkg.files)
            self.assertIn('romfs/sub/extra.txt', pkg.files)
            self.assertNotIn('costume.bin', pkg.files)
        folder = self.root / 'nupout'
        nup_format.extract(str(out), str(folder))
        found = {p.name: p.read_bytes() for p in folder.rglob('*') if p.is_file()}
        self.assertEqual(found['costume.bin'], (self.romfs / 'costume.bin').read_bytes())
        self.assertEqual(found['extra.txt'], (self.romfs / 'sub' / 'extra.txt').read_bytes())

    def test_cli_dlc_to_nup_without_base(self):
        out = self.root / 'cli-dlc.nup'
        nx.cli_main(['--input', str(self.nsp), '--output', str(out), '--to-nup',
                      '--prod-keys', str(self.prod)])
        self.assertTrue(out.is_file())
        with nup_format.Archive(out) as archive:
            self.assertEqual([p.kind for p in archive.packages], [2])
            archive.verify()

    def test_plain_nsp_dlc_roundtrip(self):
        outdir = self.root / 'plain'
        result = nx.nsp_to_nsp_dlc(str(self.nsp), str(outdir), prod_keys=str(self.prod))
        plain = Path(result['output'])
        self.assertTrue(plain.is_file())
        self.assertEqual(result['app_id'], f'{TITLE:016X}')
        info = nx.probe_container(str(plain))
        self.assertEqual(info['kind'], 'addon')
        self.assertEqual(info['title_id'], DLC_TITLE)
        self.assertEqual(info['app_id'], TITLE)
        keys = nx.Keys.load()
        container, _, jobs = nx._open_dlc(str(plain), keys, [])
        try:
            contents = {rel.split('/romfs/', 1)[1]: src.read(off, size)
                        for rel, src, off, size in jobs}
        finally:
            container.close()
        self.assertEqual(contents['costume.bin'], (self.romfs / 'costume.bin').read_bytes())
        self.assertEqual(contents['sub/extra.txt'], (self.romfs / 'sub' / 'extra.txt').read_bytes())


if __name__ == '__main__':
    unittest.main()
