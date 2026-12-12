import unittest
from support import compile,run

class HasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary=compile('tests/select.neo','select-has')
    def select(self,s):
        html=b'<section><p>A<b><i>B</i></b></p> <p>C</p><aside><i>D</i></aside></section><p>E</p>'
        return run(self.binary,s,data=html).decode().strip()
    def test_relative(self):
        for selector,want in [('p:has(i)','4'),('p:has(> i)',''),('p:has(> b > i)','4'),
                              ('p:has(+ p)','4'),('p:has(~ aside i)','4 7'),('p:has(+ aside > i)','7'),
                              ('p:has(a, > b, + aside)','4 7'),('p:not(:has(:is(b,i)))','7 10'),
                              ('p:has(section i)',''),('section:has(+ p)','3')]:
            with self.subTest(selector=selector):
                self.assertEqual(self.select(selector),want)
    def test_invalid(self):
        for selector in ('p:has()', 'p:has(>)', 'p:has(i,)', 'p:has(:not(:has(i)))','p:has(::before)'):
            self.assertTrue(self.select(selector).startswith('error'),selector)
