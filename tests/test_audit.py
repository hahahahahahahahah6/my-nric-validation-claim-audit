import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from my_nric_validation_claim_audit.audit import audit, claims, evidence, prose
from my_nric_validation_claim_audit.phrases import NRICVALIDATION, NONRICVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((NRICVALIDATION, 50), (NONRICVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NONRICVALIDATION:
            self.assertTrue(any(p in phrase for p in NRICVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in NRICVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate NRIC; verify NRIC number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate nric\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.my.nric\nstdnum.my.nric.validate(x)', 'from stdnum.my import nric as card\ncard.is_valid(x)', 'from stdnum.my.nric import validate as check\ncheck(x)', 'from custom import is_valid_nric\nis_valid_nric(x)', 'obj.check_national_registration_identity_card(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.my.nric import validate\nvalidate = other\nvalidate(x)', 'from stdnum.my import nric\nnric = other\nnric.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate NRIC.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.my.nric import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'my_nric_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-my-nric-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.my.nric import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate NRIC.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-my-nric-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc' and 'dist' not in path.parts:
                text = path.read_text(errors='ignore').lower()
                for banned in ('k' + 'orea', 'k' + 'orean', 'b' + 'rn', 'business reg' + 'istration'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'my_nric_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_nric(self):
        import datetime
        from stdnum.my import nric
        from stdnum.exceptions import InvalidLength, InvalidFormat, InvalidComponent
        for name in ('validate', 'is_valid', 'compact', 'clean', 'format',
                     'get_birth_date', 'get_birth_place'):
            self.assertTrue(callable(getattr(nric, name)))
        for name in ('calc_check_digit', 'checksum', 'mask', 'info'):
            self.assertFalse(hasattr(nric, name), name)
        for value in ('770305-02-1234', '770305021234', ' 770305 - 02 - 1234 ',
                      '770305*02*1234', '000229-02-1234', '770305-99-1234',
                      '770305021235', '770305021230',
                      '\uff17\uff17\uff10\uff13\uff10\uff15\uff10\uff12\uff11\uff12\uff13\uff14'):
            self.assertTrue(nric.is_valid(value), value)
        cases = ((InvalidLength, ('77030502123', '7703050212345', '',
                                  '770305/02/1234', '770305.02.1234')),
                 (InvalidFormat, ('77030502123A', '770305-02-123A')),
                 (InvalidComponent, ('771305-02-1234', '770230-02-1234',
                                     '770229-02-1234', '770305-17-1234',
                                     '770305-00-1234', '000000000000',
                                     '999999999999')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    nric.validate(value)
        self.assertEqual(nric.compact(' 770305 - 02 - 1234 '), '770305021234')
        self.assertEqual(nric.compact('770305*02*1234'), '770305021234')
        self.assertEqual(nric.validate('770305-02-1234'), '770305021234')
        self.assertEqual(nric.format('770305021234'), '770305-02-1234')
        self.assertEqual(nric.get_birth_date('770305021234'), datetime.date(1977, 3, 5))
        self.assertEqual(nric.get_birth_date('000229021234'), datetime.date(2000, 2, 29))
        self.assertEqual(nric.get_birth_place('770305021234')['state'], 'Kedah')


if __name__ == '__main__':
    unittest.main()
