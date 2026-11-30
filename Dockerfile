FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    bash bison build-essential ca-certificates cmake curl flex git libboost-dev \
    libgmp-dev maven ninja-build openjdk-17-jdk-headless patch pkg-config python3 \
    python3-matplotlib time && rm -rf /var/lib/apt/lists/*
ENV RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo
ENV PATH=/opt/cargo/bin:$PATH
RUN curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain 1.94.0 \
    && cargo install --locked cbindgen --version 0.29.2 \
    && chmod -R a+rwX /opt/cargo
WORKDIR /work
