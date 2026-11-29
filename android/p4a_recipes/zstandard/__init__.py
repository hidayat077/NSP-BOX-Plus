"""Minimal python-for-android recipe for zstandard's bundled C backend.

python-for-android has no zstandard recipe. This builds the `_zstandard`
extension from the upstream sdist with its bundled libzstd sources and installs
the pure-Python package into the target site-packages.
"""
from os.path import join

from pythonforandroid.recipe import CompiledComponentsPythonRecipe


class ZstandardRecipe(CompiledComponentsPythonRecipe):
    name = 'zstandard'
    version = '0.25.0'
    url = 'https://files.pythonhosted.org/packages/fd/aa/3e0508d5a5dd96529cdc5a97011299056e14c6505b678fd58938792794b1/zstandard-{version}.tar.gz'

    depends = ['python3']
    patches = ['fix_py39compat.patch']
    call_hostpython_via_targetpython = False
    install_in_hostpython = False
    # The cffi backend would need cffi at runtime; the C backend is enough.
    setup_extra_args = ['--no-cffi-backend']

    def get_recipe_env(self, arch=None, **kwargs):
        arch = arch or self.filtered_archs[0]
        env = super().get_recipe_env(arch, **kwargs)
        # setup.py honours this to produce a target-compatible extension name.
        major_minor = ''.join(self.ctx.python_recipe.version.split('.')[:2])
        env['SETUPTOOLS_EXT_SUFFIX'] = '.cpython-{}-{}'.format(
            major_minor, arch.command_prefix)
        env['ZSTD_WARNINGS_AS_ERRORS'] = ''
        return env


recipe = ZstandardRecipe()
