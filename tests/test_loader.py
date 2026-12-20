from pathlib import Path
import os
from unittest.mock import patch
import unittest

from tools import consumer
from recompcore.dependencies import checked_kit


class Loader(unittest.TestCase):
    def test_invalid_explicit(self):
        for value in ('',str(Path(__file__).resolve())):
            with patch.dict(os.environ,RECOMP_CORE_ROOT=value):
                with self.assertRaises(ValueError): consumer.activate()

    def test_bad_revision(self):
        with patch('recompcore.dependencies.REVISION','invalid'):
            with self.assertRaises(ValueError): checked_kit()
