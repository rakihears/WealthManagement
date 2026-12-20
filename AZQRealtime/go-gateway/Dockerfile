FROM golang:1.23-alpine AS builder
WORKDIR /app
COPY go.mod ./
RUN go mod tidy || true
COPY . .
RUN go mod tidy && CGO_ENABLED=0 GOOS=linux go build -o /azq-go-gateway .

FROM alpine:3.20
WORKDIR /app
COPY --from=builder /azq-go-gateway /usr/local/bin/azq-go-gateway
EXPOSE 8080
CMD ["azq-go-gateway"]
