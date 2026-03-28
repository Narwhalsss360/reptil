from reptil import reptil
from reptil.dbg import set_debug

set_debug()
cmd: str = "license template MIT A=B B=C --substitution C=D --source 1 --strict"
# """ignore template --domain Internet Alteryx.gitignore AltiumDesigner.gitignore V.gitignore Xilinx.gitignore libogc.gitignore Python.gitignore VisualStudio.gitignore  VisualStudioCode.gitignore"""
reptil(cmd)
