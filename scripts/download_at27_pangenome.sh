#!/bin/bash
set -euo pipefail

# 下载 Igolkina et al. (2025, Nature Genetics, PRJEB73474) 27 份拟南芥泛基因组组装
# 用法:
#   bash scripts/download_at27_pangenome.sh /Users/lixiang/Downloads/GeneKin/arabidopsis_pangenome_27 subset3
#   bash scripts/download_at27_pangenome.sh /Users/lixiang/Downloads/GeneKin/arabidopsis_pangenome_27 all27

OUT_DIR="${1:-/Users/lixiang/Downloads/GeneKin/arabidopsis_pangenome_27}"
MODE="${2:-subset3}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MANIFEST="${SCRIPT_DIR}/../examples/at_pangenome_27/manifest_27_accessions.tsv"
DATASETS_BIN="${DATASETS_BIN:-/Users/lixiang/miniforge3/envs/ncbi-datasets-cli/bin/datasets}"

if [ ! -x "${DATASETS_BIN}" ]; then
  DATASETS_BIN="$(command -v datasets || true)"
fi
if [ -z "${DATASETS_BIN}" ]; then
  echo "ERROR: ncbi-datasets-cli 'datasets' binary not found." >&2
  exit 1
fi

mkdir -p "${OUT_DIR}/assemblies"

if [ "${MODE}" = "subset3" ]; then
  ACCESSIONS=("GCA_965601315.1" "GCA_965601045.1" "GCA_965601155.1")
  ZIP_FILE="${OUT_DIR}/at3_representative.zip"
else
  mapfile -t ACCESSIONS < <(tail -n +2 "${MANIFEST}" | cut -f1 | awk '{print $1 ".1"}')
  ZIP_FILE="${OUT_DIR}/at27_full_pangenome.zip"
fi

echo "Downloading ${#ACCESSIONS[@]} Arabidopsis thaliana assemblies (${MODE}) to ${ZIP_FILE} ..."
"${DATASETS_BIN}" download genome accession "${ACCESSIONS[@]}" --include genome --filename "${ZIP_FILE}"

EXTRACT_DIR="${OUT_DIR}/extracted_${MODE}"
mkdir -p "${EXTRACT_DIR}"
unzip -q -o "${ZIP_FILE}" -d "${EXTRACT_DIR}"

# 将解压出的基因组软链/复制到统一扁平目录，按 品系名_GCA.fna 命名供 GeneKin 一键扫描
python3 - "${MANIFEST}" "${EXTRACT_DIR}" "${OUT_DIR}/assemblies" <<'PY'
import pathlib, shutil, sys

manifest = pathlib.Path(sys.argv[1])
extract_dir = pathlib.Path(sys.argv[2])
asm_dir = pathlib.Path(sys.argv[3])
asm_dir.mkdir(parents=True, exist_ok=True)

acc_to_name = {}
for line in manifest.read_text(encoding="utf-8").splitlines()[1:]:
    parts = line.split("\t")
    if len(parts) >= 2:
        short = parts[1].replace(".PacBio_CLR_Assembly", "")
        acc_to_name[parts[0]] = short

count = 0
for fna in sorted(extract_dir.glob("ncbi_dataset/data/GCA_*/*_genomic.fna")):
    gca = fna.parent.name.split(".")[0]
    label = acc_to_name.get(gca, gca).replace("/", "_")
    dst = asm_dir / f"{label}_{gca}.fna"
    if not dst.exists():
        shutil.copy2(fna, dst)
    count += 1
print(f"Prepared {count} assembly FASTA files in {asm_dir}")
PY
