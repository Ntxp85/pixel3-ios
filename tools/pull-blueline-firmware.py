#!/usr/bin/env python3
"""Copy generic Pixel 3 firmware from a rooted Android device into ignored work/.

  python3 tools/pull-blueline-firmware.py [--serial SERIAL]

No modem calibration, EFS, persist, or other per-device partitions are read.
The output is deliberately required to remain Git-ignored.
"""
import argparse
import hashlib
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'work/vendor-fw/blueline'
FIRMWARE = (
    '/vendor/firmware/a630_gmu.bin',
    '/vendor/firmware/a630_sqe.fw',
    '/vendor/firmware/a630_zap.mdt',
    '/vendor/firmware/a630_zap.elf',
    '/vendor/firmware/a630_zap.b00',
    '/vendor/firmware/a630_zap.b01',
    '/vendor/firmware/a630_zap.b02',
    '/vendor/firmware/wlanmdsp.mbn',
    '/vendor/firmware/modemuw.jsn',
    '/vendor/firmware/bdwlan-blueline.bin',
    '/vendor/firmware/crbtfw21.tlv',
    '/vendor/firmware/crnv21.bin',
    '/vendor/firmware/wlan/qca_cld/WCNSS_qcom_cfg.ini',
)


def adb(serial, *args, **kwargs):
    command = ['adb']
    if serial:
        command.extend(('-s', serial))
    return subprocess.run(command + list(args), check=True, **kwargs)


def remote_files(serial):
    listing = adb(serial, 'shell', 'su', '-c', 'ls -1 /vendor/firmware_mnt/image',
                  stdout=subprocess.PIPE, text=True).stdout.splitlines()
    segments = sorted(
        name for name in listing
        if name in ('modem.mdt', 'modemr.jsn')
        or (name.startswith('modem.b') and name[7:].isdigit())
    )
    if 'modem.mdt' not in segments or 'modemr.jsn' not in segments:
        raise RuntimeError('modem.mdt or modemr.jsn is missing from the device')
    return FIRMWARE + tuple('/vendor/firmware_mnt/image/' + name for name in segments)


def output_path(remote):
    if remote.startswith('/vendor/firmware_mnt/image/'):
        return OUTPUT / 'modem' / remote.rsplit('/', 1)[1]
    return OUTPUT / 'firmware' / remote.removeprefix('/vendor/firmware/')


def copy_file(serial, remote):
    target = output_path(remote)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + '.part')
    try:
        with temporary.open('wb') as output:
            adb(serial, 'exec-out', 'su', '-c', 'cat ' + remote,
                stdout=output, stderr=subprocess.PIPE)
        temporary.replace(target)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    data = target.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    print('{}: {} bytes {}'.format(remote, len(data), digest))
    return '{}  {}'.format(digest, target.relative_to(ROOT).as_posix())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--serial', help='ADB serial (required when multiple devices are connected)')
    args = parser.parse_args()

    devices = []
    result = subprocess.run(['adb', 'devices'], check=True, stdout=subprocess.PIPE, text=True)
    for line in result.stdout.splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 2 and fields[1] == 'device':
            devices.append(fields[0])
    serial = args.serial
    if serial is None:
        if len(devices) != 1:
            raise SystemExit('connect exactly one ADB device or pass --serial')
        serial = devices[0]
    elif serial not in devices:
        raise SystemExit('ADB device is not connected or not authorized: ' + serial)

    device = adb(serial, 'shell', 'getprop', 'ro.product.device',
                 stdout=subprocess.PIPE, text=True).stdout.strip()
    if device != 'blueline':
        raise SystemExit('expected Pixel 3 blueline, found: ' + (device or '<unknown>'))
    uid = adb(serial, 'shell', 'su', '-c', 'id -u',
              stdout=subprocess.PIPE, text=True).stdout.strip()
    if uid != '0':
        raise SystemExit('root shell required (su -c id -u returned {})'.format(uid))

    relative = OUTPUT.relative_to(ROOT).as_posix()
    ignored = subprocess.run(
        ['git', 'check-ignore', '-q', relative], cwd=str(ROOT)
    )
    if ignored.returncode != 0:
        raise SystemExit('refusing to write firmware outside a Git-ignored path: ' + relative)

    OUTPUT.mkdir(parents=True, exist_ok=True)
    sums = [copy_file(serial, remote) for remote in remote_files(serial)]
    (OUTPUT / 'SHA256SUMS').write_text('\n'.join(sums) + '\n', encoding='ascii')
    print('Copied {} generic firmware files to {} (Git-ignored).'.format(len(sums), relative))
    print('No per-device calibration or identity partitions were read.')


if __name__ == '__main__':
    main()
