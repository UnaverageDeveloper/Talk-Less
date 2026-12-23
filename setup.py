"""
Setup configuration for Talk-Less
"""

from setuptools import setup, find_packages
from pathlib import Path

# Read README
readme_file = Path(__file__).parent / "README.md"
long_description = readme_file.read_text(encoding="utf-8") if readme_file.exists() else ""


def _read_requirements(filename: str) -> list[str]:
    req_path = Path(__file__).parent / filename
    if not req_path.exists():
        return []
    lines = req_path.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]


setup(
    name="talk-less",
    version="0.1.0",
    description="Open-source, public-good AI-assisted news platform",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Talk-Less Contributors",
    url="https://github.com/UnaverageDeveloper/Talk-Less",
    license="AGPL-3.0",
    packages=find_packages(),
    python_requires=">=3.11",
    install_requires=_read_requirements("requirements.txt"),
    extras_require={
        "dev": _read_requirements("requirements-dev.txt"),
        "ml": _read_requirements("requirements-ml.txt"),
    },
    classifiers=[
        "Development Status :: 2 - Pre-Alpha",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: GNU Affero General Public License v3",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.11",
        "Topic :: Internet :: WWW/HTTP",
        "Topic :: Text Processing",
    ],
)
