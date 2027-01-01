from setuptools import setup

setup(
    name='scalesmithy',
    version='3.0.0',
    py_modules=['musicalclasses', 'utils', 'scalesmithy', 'logutils', 'chordquality', 'chordindicator'],
    packages=['scalesmithy_data'],
    package_data={
        'scalesmithy_data': [
            'SavedScales/*.json',
            'resources/*',
            'help/*',
        ],
    },
    url='https://github.com/KeithSBB/Scale_Smithy',
    license='MIT',
    author='KeithSBB',
    author_email='keith@santabayanian.com',
    description='Musical scales Tool',
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Musicians",
        "Programming Language :: Python :: 3.11",
    ],
    keywords="music, music theory, scales, chords, composition",
    python_requires=">=3.11, <4",
    install_requires=[
        'PyQt6>=6.8',
        'mido>=1.3.3',
        'python-rtmidi>=1.5.8',
        'shapely>=2.0',
    ],
    entry_points={
        'console_scripts': [
            'scalesmithy=scalesmithy:main',
        ],
    },
)
