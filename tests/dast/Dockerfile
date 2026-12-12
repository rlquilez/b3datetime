# Imagem do OWASP ZAP usada pelo DAST (job "DAST · OWASP ZAP"), fixada por versão e digest.
# Fica num Dockerfile — e não numa linha `docker run` do workflow — para o Dependabot
# (ecossistema docker, diretório /tests/dast) propor as versões novas.
FROM ghcr.io/zaproxy/zaproxy:2.17.1@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c

# Já é o usuário da imagem base (`zap`, uid/gid 1000); declarado para o Trivy (DS002)
# não supor root, e numérico pelo hadolint (DL3066). Ferramenta de varredura de vida
# curta: não há serviço a monitorar.
USER 1000:1000
HEALTHCHECK NONE
