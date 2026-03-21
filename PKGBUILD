_name=reptil
pkgname=python-$_name
pkgver=0.5.0
pkgrel=1
pkgdesc='Repo utilities'
arch=('any')
url='https://github.com/Narwhalsss360'
license=('MIT')
makedepends=(python-build python-installer python-wheel python-setuptools python-setuptools-scm)
depends=('python-npycli')

build() {
    cd ..
    python -m build --wheel --no-isolation
}

package() {
    cd ..
    python -m installer --destdir="$pkgdir" dist/*.whl
}
