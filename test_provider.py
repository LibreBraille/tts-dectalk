"""Tests for the DECtalk provider.

Run after build.sh. Environment:
  PROVIDER_DIR  where build.sh wrote provider and provider-host (default: ./dist)
  QEMU_ARM      a command that runs ARM Linux programs, such as qemu-arm.
                When it is unset the tests that run the ARM binary are skipped.
"""
from pathlib import Path
import array
import hashlib
import io
import os
import shlex
import shutil
import signal
import subprocess
import time
import unittest
import wave

BASE = Path(__file__).resolve().parent
PROVIDERS = Path(os.environ.get('PROVIDER_DIR', BASE / 'dist')).resolve()
QEMU = shlex.split(os.environ.get('QEMU_ARM', ''))
PEOPLE = {'paul': 'Paul', 'betty': 'Betty', 'harry': 'Harry', 'frank': 'Frank', 'dennis': 'Dennis',
          'kit': 'Kit', 'ursula': 'Ursula', 'rita': 'Rita', 'wendy': 'Wendy'}


class Provider(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for name in ('provider', 'provider-host'):
            assert (PROVIDERS / name).is_file(), name + ' is missing; run build.sh first'
        cls.command = [str(PROVIDERS / 'provider-host')]

    def run_provider(self, *args, text=b'', arm=False, **kwargs):
        command = (QEMU + [str(PROVIDERS / 'provider')]) if arm else self.command
        return subprocess.run(command + list(args), input=text, capture_output=True, timeout=60, **kwargs)

    def pcm(self, p):
        self.assertEqual(p.returncode, 0, p.stderr.decode(errors='replace'))
        self.assertEqual(p.stdout[:4], b'RIFF')
        self.assertEqual(len(p.stdout), int.from_bytes(p.stdout[4:8], 'little') + 8)
        with wave.open(io.BytesIO(p.stdout)) as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 11025))
            pcm = wav.readframes(wav.getnframes())
        self.assertGreater(len(pcm), 2000)
        values = array.array('h', pcm)
        self.assertGreater(max(values) - min(values), 500)
        return pcm

    def test_all_native_people_are_listed_and_produce_distinct_speech(self):
        p = self.run_provider('voices')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(dict(line.split('\t') for line in p.stdout.decode().splitlines()), PEOPLE)
        hashes = set()
        for person in PEOPLE:
            with self.subTest(person=person):
                pcm = self.pcm(self.run_provider('synthesize', person, '145',
                                                 text=b'Hello. This is the DECtalk speech test.'))
                hashes.add(hashlib.sha256(pcm).hexdigest())
        self.assertEqual(len(hashes), len(PEOPLE), 'voice selections did not change actual synthesis')

    def test_rate_changes_actual_audio_duration(self):
        text = b'This sentence verifies that the selected speech rate changes the resulting waveform.'
        slow = self.pcm(self.run_provider('synthesize', 'paul', '80', text=text))
        fast = self.pcm(self.run_provider('synthesize', 'paul', '450', text=text))
        self.assertGreater(len(slow), len(fast) * 2)

    def test_utf8_is_accepted_independently_of_locale(self):
        self.pcm(self.run_provider('synthesize', 'betty', '145', text='Café, naïve. “Hello”—world…'.encode(),
                                   env=dict(os.environ, LANG='C', LC_ALL='C')))

    def test_single_character_and_space_announcements(self):
        for text in (b'a', b'space', b'backspace'):
            with self.subTest(text=text):
                self.pcm(self.run_provider('synthesize', 'paul', '145', text=text))

    def test_pcm_limit_fails_without_partial_wave(self):
        p = self.run_provider('synthesize', 'paul', '80', text=b'word ' * 13000)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(p.stdout, b'')
        self.assertIn(b'16 MiB', p.stderr)

    def test_rejects_bad_arguments_invalid_utf8_and_oversized_input_without_wave(self):
        cases = [(('synthesize', 'missing', '145'), b'hello'), (('synthesize', 'paul', '79'), b'hello'),
                 (('synthesize', 'paul', '451'), b'hello'), (('synthesize', 'paul', '145x'), b'hello'),
                 (('synthesize', 'paul', '145'), b'\xff'), (('synthesize', 'paul', '145'), b'\xc0\x80'),
                 (('synthesize', 'paul', '145'), b'hello\0secret'),
                 (('synthesize', 'paul', '145'), b'a' * 65537)]
        for args, text in cases:
            with self.subTest(args=args, text_length=len(text)):
                p = self.run_provider(*args, text=text)
                self.assertNotEqual(p.returncode, 0)
                self.assertEqual(p.stdout, b'')

    def test_worker_group_term_cancels_without_descendants(self):
        p = subprocess.Popen(self.command + ['synthesize', 'paul', '80'], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        try:
            # Popen has completed exec; keep an active input read pending rather
            # than cancelling a child that has not yet entered the provider.
            p.stdin.write(b'Pending input')
            p.stdin.flush()
            time.sleep(.02)
            os.killpg(p.pid, signal.SIGTERM)
            p.communicate(timeout=2)
            self.assertLess(p.returncode, 0)
            with self.assertRaises(ProcessLookupError):
                os.killpg(p.pid, 0)
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
                p.communicate()

    def test_manifest_names_the_installed_command_and_default_voice(self):
        conf = dict(line.split('=', 1) for line in (BASE / 'provider.conf').read_text().splitlines() if line)
        self.assertEqual(conf, {'name': 'DECtalk', 'command': '/opt/lib/tts-dectalk/provider',
                                'default_voice': 'paul'})
        self.assertIn('paul', PEOPLE)

    def test_notices_and_licenses_are_present(self):
        for name in ('UPSTREAM-NOTICES.txt', 'licenses/GCC-COPYRIGHT.txt', 'licenses/GLIBC-COPYRIGHT.txt',
                     'licenses/GPL-3.txt', 'licenses/LGPL-2.1.txt'):
            self.assertGreater((BASE / name).stat().st_size, 1000, name)

    @unittest.skipUnless(shutil.which('arm-linux-gnueabihf-readelf'), 'arm-linux-gnueabihf-readelf is missing')
    def test_arm_executable_is_static_hardfloat(self):
        binary = str(PROVIDERS / 'provider')
        self.assertIn('hard-float ABI', subprocess.check_output(['arm-linux-gnueabihf-readelf', '-h', binary], text=True))
        self.assertNotIn('INTERP', subprocess.check_output(['arm-linux-gnueabihf-readelf', '-l', binary], text=True))

    @unittest.skipUnless(QEMU, 'QEMU_ARM is not set')
    def test_arm_audio_matches_host_for_all_people(self):
        text = b'Hello. This is the DECtalk speech test.'
        for person in PEOPLE:
            with self.subTest(person=person):
                self.assertEqual(self.pcm(self.run_provider('synthesize', person, '145', text=text)),
                                 self.pcm(self.run_provider('synthesize', person, '145', text=text, arm=True)))

    @unittest.skipUnless(QEMU, 'QEMU_ARM is not set')
    def test_arm_voices_rate_and_rejections(self):
        voices = self.run_provider('voices', arm=True)
        self.assertEqual(dict(line.split('\t') for line in voices.stdout.decode().splitlines()), PEOPLE)
        text = b'This sentence verifies that the selected speech rate changes the resulting waveform.'
        slow = self.pcm(self.run_provider('synthesize', 'paul', '80', text=text, arm=True))
        fast = self.pcm(self.run_provider('synthesize', 'paul', '450', text=text, arm=True))
        self.assertGreater(len(slow), len(fast) * 2)
        for args, data in [(('synthesize', 'paul', '79'), b'hello'), (('synthesize', 'paul', '145'), b'\xff')]:
            p = self.run_provider(*args, text=data, arm=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual(p.stdout, b'')


if __name__ == '__main__':
    unittest.main()
