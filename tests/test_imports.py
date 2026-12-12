import unittest
from support import check_imports

class ImportPolicy(unittest.TestCase):
    def test_target_specific_imports(self):
        for target in ['x86_64-pc-linux-gnu','aarch64-unknown-linux-gnu','arm64-apple-darwin24.0']:
            def check(*names):
                check_imports(dict(target=target,undefined_symbols=names))
            check()
            with self.assertRaises(AssertionError):
                check('_malloc')
            if 'darwin' in target:
                check('_dladdr','_dispatch_apply_f')
            else:
                with self.assertRaises(AssertionError):
                    check('_dladdr')
