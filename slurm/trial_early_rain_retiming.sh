#!/bin/bash
#SBATCH --job-name=rain-retiming-early-era-calendar-trial
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --tmp=120G
#SBATCH --time=00:30:00
#SBATCH --array=0-3%4
#SBATCH --output=forcing/logs/rain-retiming-early-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
days=(1982-01-15 1982-01-16 1982-07-15 1982-07-16)
"$HYDRO_OPS_PYTHON" bin/benchmark_prism_retiming_calendar.py --day "${days[$SLURM_ARRAY_TASK_ID]}"
