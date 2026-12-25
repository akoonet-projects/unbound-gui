"""Chaque fichier de tests peut etre lance seul."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / 'app'))
