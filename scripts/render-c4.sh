#!/usr/bin/env bash
# Renders every view of docs/c4/workspace.dsl to docs/c4/<view>.svg. Needs Docker only.
set -euo pipefail

STRUCTURIZR=structurizr/structurizr:2026.10.26
PLANTUML=plantuml/plantuml:1.2026.10

c4="$(cd "$(dirname "$0")/../docs/c4" && pwd)"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
user="$(id -u):$(id -g)"

docker run --rm --user "$user" -e HOME=/tmp -v "$c4:/c4:ro" -v "$out:/out" "$STRUCTURIZR" \
  export -workspace /c4/workspace.dsl -format plantuml -output /out
rm -f "$out"/*-key.puml
docker run --rm --user "$user" -e HOME=/tmp -v "$out:/out" --entrypoint sh "$PLANTUML" \
  -c 'java -Djava.awt.headless=true -jar /opt/plantuml.jar -nometadata -failfast2 -tsvg /out/*.puml'

rm -f "$c4"/*.svg
for svg in "$out"/structurizr-*.svg; do
  name="$(basename "$svg")"
  cp "$svg" "$c4/${name#structurizr-}"
done
