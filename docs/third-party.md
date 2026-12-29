# Third-party components

FinanceBot installs dependencies from published packages. The release tree contains no vendored library code, bank SDKs, fonts or certificates. Package licenses and notices should remain with the dependencies when redistributing an installed environment or container.

| Runtime package | License |
| --- | --- |
| Requests | Apache-2.0 |
| urllib3 | MIT |
| charset-normalizer | MIT |
| idna | BSD-3-Clause |
| certifi | MPL-2.0 |
| cairocffi | BSD-3-Clause |
| cffi | MIT-0 |
| pycparser | BSD-3-Clause |
| XlsxWriter | BSD-2-Clause |

certifi's MPL-2.0 terms apply to the covered files when redistributed. The source of those files and license notices must be available as required by MPL-2.0. Apache-2.0 packages carry their original license and notices. This does not prevent publishing the separate FinanceBot source under MIT after owner approval.

The Docker image uses the CPython Debian base, system Cairo, DejaVu Sans and tzdata. For redistribution of an image, preserve the base and OS packages' copyright notices and satisfy any applicable source availability requirements for the shipped binaries. The Dockerfile keeps Debian package notices. Cairo is available under LGPL-2.1-only or MPL-1.1. The DejaVu package notices cover the embedded PDF font. Review bank-provider terms independently before enabling your own connection.

[certifi](https://github.com/certifi/python-certifi) · [Cairo](https://www.cairographics.org/) · [cairocffi](https://github.com/Kozea/cairocffi) · [DejaVu Fonts](https://dejavu-fonts.github.io/)
