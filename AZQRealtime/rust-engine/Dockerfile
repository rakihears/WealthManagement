FROM rust:1.86-slim AS builder
WORKDIR /app
COPY Cargo.toml ./
COPY src ./src
RUN cargo build --release

FROM debian:bookworm-slim
WORKDIR /app
COPY --from=builder /app/target/release/azq-rust-engine /usr/local/bin/azq-rust-engine
EXPOSE 8090
CMD ["azq-rust-engine"]
