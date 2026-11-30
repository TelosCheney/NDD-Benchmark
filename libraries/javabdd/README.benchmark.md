# JavaBDD benchmark integration

This directory contains the independent upstream JavaBDD 1.0b2 source
distribution from SourceForge. It is not copied from the NDD implementations
in this repository.

The benchmark uses both implementations shipped by JavaBDD:

- `JavaBDD`: the pure Java `JFactory` backend.
- `JavaBDD-C`: the JNI `BuDDyFactory` backend, built from the BuDDy source that
  is bundled in the JavaBDD source distribution.

The original build predates modern JDKs and invokes the removed `javah` tool.
The repository-level benchmark runner compiles the Java sources with
`javac -h` and builds the JNI library with CMake instead. CMake selects the
native library suffix for Linux, macOS, and Windows. A JDK with JNI headers, a
C compiler, and CMake are required for `JavaBDD-C`; `JavaBDD` itself only
requires the JDK.

Upstream source: https://sourceforge.net/projects/javabdd/files/javabdd-src/

Imported archive: `javabdd_src_1.0b2.tar.gz`

SHA-256: `d283bfeb1e004185baee72954735466bb08994c97fb2ecffa1b6a5f03b6faf11`
