#!/usr/bin/env bash
# wait-for-db.sh: Waits for PostgreSQL to be ready before running database migrations

set -e

host="$1"
port="$2"
user="$3"
db="$4"

shift 4
cmd="$@"

echo "Waiting for PostgreSQL ($host:$port) to be ready..."

until PGPASSWORD=$POSTGRES_PASSWORD pg_isready -h "$host" -p "$port" -U "$user" -d "$db"; do
  >&2 echo "Postgres is unavailable - sleeping 2s..."
  sleep 2
done

>&2 echo "PostgreSQL is up and running!"
exec $cmd
