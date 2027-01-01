#!/bin/sh
# Checks a running Docker setup: a new student uploads a Word file, and it can be searched.
# Usage: infra/smoke.sh file.docx [http://localhost:8080]
set -eu
api="${2:-http://localhost:8080}/api/v1"
json='Content-Type: application/json'
token=$(curl -sf "$api/auth/register" -H "$json" -d "{\"email\":\"smoke-$(date +%s)@example.com\",\"password\":\"correct horse battery\",\"full_name\":\"Smoke Test\",\"is_adult\":true,\"accepts_terms\":true}" | jq -r .access_token)
auth="Authorization: Bearer $token"
semester=$(curl -sf "$api/semesters" -H "$auth" -H "$json" -d '{"name":"S","starts_on":"2026-09-01","ends_on":"2027-01-31"}' | jq -r .id)
course=$(curl -sf "$api/courses" -H "$auth" -H "$json" -d "{\"semester_id\":\"$semester\",\"title\":\"C\"}" | jq -r .id)
curl -sf "$api/courses/$course/uploads" -H "$auth" -F "files=@$1" >/dev/null
for _ in $(seq 45); do
  status=$(curl -sf "$api/courses/$course/materials" -H "$auth" | jq -r '.items[0].status')
  case $status in queued | processing) sleep 2 ;; *) break ;; esac
done
echo "Document: $status"
test "$status" = ready
curl -sf "$api/courses/$course/search?q=validation" -H "$auth" | jq -e '.items | length > 0'
