import unittest

from cryptography.exceptions import InvalidTag

from maker import vault


class Vault(unittest.TestCase):
    def test_seal_roundtrip(self):
        blob = vault.seal('방송'.encode(), 'pass')
        self.assertEqual(blob[:3], b'MB1')
        self.assertEqual(vault.unseal(blob, 'pass').decode(), '방송')

    def test_wrong_passphrase_fails(self):
        with self.assertRaises(InvalidTag):
            vault.unseal(vault.seal(b'x', 'pass'), 'other')

    def test_broken_bytes_fail(self):
        blob = vault.seal(b'x' * 100, 'pass')
        with self.assertRaises(InvalidTag):
            vault.unseal(blob[:-1] + bytes([blob[-1] ^ 1]), 'pass')
        with self.assertRaises(ValueError):
            vault.unseal(b'<html>404', 'pass')

    def test_same_input_gives_different_bytes(self):
        self.assertNotEqual(vault.seal(b'x', 'pass'), vault.seal(b'x', 'pass'))

    def test_new_passphrase_is_long_and_random(self):
        a, b = vault.new_passphrase(), vault.new_passphrase()
        self.assertNotEqual(a, b)
        # 31글자 중 28자라 130비트를 넘는다
        self.assertRegex(a, r'^([a-hj-km-np-z2-9]{4}-){6}[a-hj-km-np-z2-9]{4}$')


if __name__ == '__main__':
    unittest.main()
