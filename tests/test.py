from reptil import reptil
from reptil.dbg import set_debug

set_debug()
reptil("""ignorer template Python.gitignore VisualStudioCode.gitignore Vim.gitignore""")
