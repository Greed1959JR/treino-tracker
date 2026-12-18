"""Servidor do app em produção (lido sozinho pelo comando: gunicorn app:app).

UM processo só, com várias linhas de atendimento. Não aumente "workers": o cronômetro do
descanso, os limites de tentativa de login e os caches ficam na memória do processo. Com dois,
"cancelar descanso" poderia cair no processo errado e o aviso tocaria mesmo assim.
"""
import os

bind = f"0.0.0.0:{os.getenv('PORT', '10000')}"
workers = 1
worker_class = "gthread"
threads = int(os.getenv("GUNICORN_THREADS", "8"))
timeout = 120           # a IA pode demorar para montar um treino
graceful_timeout = 30
keepalive = 65          # o Render reaproveita a conexão; evita erro 502 ocasional
worker_tmp_dir = "/dev/shm" if os.path.isdir("/dev/shm") else None
