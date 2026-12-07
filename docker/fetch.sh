#!/bin/sh
# Download every tool in tools.lock for one architecture, check its sha256,
# and put its binary in $2 (a bin directory). Fails on any mismatch.
set -eu
lock=$1 bindir=$2 arch=$3
mkdir -p "$bindir"
grep -v '^#' "$lock" | awk -F'\t' -v a="$arch" 'NF && $3 == a' |
while IFS="$(printf '\t')" read -r name version _ sha binary url; do
  work=$(mktemp -d)
  file="$work/$(basename "$url")"
  curl -fsSL --retry 3 -o "$file" "$url"
  echo "$sha  $file" | sha256sum -c --quiet -
  if [ "$binary" = "@file" ]; then  # keep the download as it is (a .deb, say)
    install -m 0644 "$file" "$bindir/$(basename "$url")"
    echo "$name $version -> $bindir/$(basename "$url")"
    rm -rf "$work"
    continue
  fi
  case "$binary" in @dir:*)  # keep the whole archive (an app with its runtime), link its binary
    exe=${binary#@dir:} dest="$(dirname "$bindir")/lib/$name"
    mkdir -p "$dest"
    tar -xzf "$file" -C "$dest"
    chmod 0755 "$dest/$exe"
    ln -sf "../lib/$name/$exe" "$bindir/$exe"
    echo "$name $version -> $dest ($bindir/$exe)"
    rm -rf "$work"
    continue
  esac
  mkdir "$work/x"
  case "$file" in
    *.tar.gz|*.tgz) tar -xzf "$file" -C "$work/x" ;;
    *.whl|*.zip) unzip -q "$file" -d "$work/x" ;;
    *) cp "$file" "$work/x/$binary" ;;  # a bare executable
  esac
  # Prefer */bin/<binary>: archives can hold other files with the same name.
  found=$(find "$work/x" -type f -path "*/bin/$binary" | head -n 1)
  [ -n "$found" ] || found=$(find "$work/x" -type f -name "$binary" | head -n 1)
  [ -n "$found" ] || { echo "no $binary in $url" >&2; exit 1; }
  install -m 0755 "$found" "$bindir/$binary"
  echo "$name $version -> $bindir/$binary"
  rm -rf "$work"
done
