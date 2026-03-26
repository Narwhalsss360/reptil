from reptil import reptil
from reptil.dbg import set_debug

set_debug()
cmd: str = """ignore template --domain Internet Alteryx.gitignore AltiumDesigner.gitignore V.gitignore Xilinx.gitignore libogc.gitignore Python.gitignore VisualStudio.gitignore  VisualStudioCode.gitignore"""
reptil(cmd)
