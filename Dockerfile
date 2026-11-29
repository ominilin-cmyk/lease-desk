FROM frappe/erpnext:v16.54.0@sha256:32145acc7f699dc598ca141018a95ebf8e56f516d4a0e76beb7287ae68b303b8 AS pdf-runtime
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends libreoffice-writer fonts-noto-cjk fonts-liberation fontconfig libseccomp2 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*
COPY deploy/notice-fonts.conf /etc/fonts/conf.d/65-commercial-notice.conf
RUN fc-cache -f && fc-match '宋体:lang=zh-cn' | grep -q 'Noto Serif CJK SC' && soffice --version

FROM pdf-runtime
# Frappe uses GnuPG for sites that enable encrypted backups.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gpg-agent \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*
USER frappe
WORKDIR /home/frappe/frappe-bench
COPY --chown=frappe:frappe mall_ops/pyproject.toml apps/mall_ops/pyproject.toml
COPY --chown=frappe:frappe mall_ops/mall_ops/ apps/mall_ops/mall_ops/
RUN env/bin/pip install --no-cache-dir setuptools==80.9.0 \
    && env/bin/pip install --no-build-isolation --no-deps -e apps/mall_ops \
    && ln -s /home/frappe/frappe-bench/apps/mall_ops/mall_ops/public assets/mall_ops \
    && env/bin/python -c 'import mall_ops, pypdfium2, pypdf, PIL, lxml, requests'
