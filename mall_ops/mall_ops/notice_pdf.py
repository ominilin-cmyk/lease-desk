"""Convert a filled Word notice to a searchable, font-embedded PDF, offline."""
import io
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from lxml import etree
from pypdf import PdfReader


class NoticePDFError(ValueError):
    """A conversion failed before any PDF was returned."""


WORKER = Path(__file__).with_name("notice_pdf_worker.py")
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CJK = re.compile(r"[\u3400-\u9fff\U00020000-\U0002fa1f]")
PDF_FILTER = 'pdf:writer_pdf_Export:{"SelectPdfVersion":{"type":"long","value":"2"}}'


def _check_docx(content):
    if not isinstance(content, bytes) or not content or len(content) > 16 * 1024**2:
        raise NoticePDFError("请输入不超过16 MB的有效Word收费通知书")
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    try:
        with ZipFile(io.BytesIO(content)) as archive:
            infos = archive.infolist()
            names = {entry.filename for entry in infos}
            if (len(infos) > 2000 or len(names) != len(infos)
                    or sum(entry.file_size for entry in infos) > 64 * 1024**2):
                raise NoticePDFError("Word文件内容过大或含有重复部件")
            if any(name.lower().startswith(("word/activex/", "word/embeddings/"))
                   or name.lower().endswith("vbaproject.bin") for name in names):
                raise NoticePDFError("请使用不含宏、控件或嵌入程序的Word通知书")
            types = etree.fromstring(archive.read("[Content_Types].xml"), parser)
            if not any(node.get("PartName") == "/word/document.xml" and
                       node.get("ContentType") == "application/vnd.openxmlformats-officedocument."
                       "wordprocessingml.document.main+xml" for node in types):
                raise NoticePDFError("文件不是标准DOCX文档")
            for name in names:
                if name.endswith(".rels"):
                    rels = etree.fromstring(archive.read(name), parser)
                    if any(rel.get("TargetMode") == "External" and
                           not rel.get("Type", "").endswith("/hyperlink") for rel in rels):
                        raise NoticePDFError("Word通知书使用了外部资源，请先将图片或模板内容嵌入文件")
            root = etree.fromstring(archive.read("word/document.xml"), parser)
            if root.tag != WORD_NS + "document" or root.getroottree().docinfo.doctype:
                raise NoticePDFError("Word正文格式无效")
            return set(CJK.findall("".join(root.itertext(WORD_NS + "t"))))
    except (KeyError, BadZipFile, etree.XMLSyntaxError, RuntimeError) as exc:
        raise NoticePDFError("无法读取Word通知书的正文或资源") from exc


@contextmanager
def _slot():
    import fcntl

    directory = Path(tempfile.gettempdir()) / f"mall-notice-pdf-slots-{os.getuid()}"
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_uid != os.getuid():
        raise NoticePDFError("PDF转换临时目录权限异常")
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        for number in range(2):
            with (directory / str(number)).open("ab") as handle:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                yield
                return
        time.sleep(0.15)
    raise NoticePDFError("本机PDF转换任务繁忙，请稍后重试")


def _embedded(font):
    font = font.get_object()
    if font.get("/Subtype") == "/Type0":
        return bool(font.get("/DescendantFonts")) and all(_embedded(f) for f in font["/DescendantFonts"])
    if font.get("/Subtype") == "/Type3":
        return bool(font.get("/CharProcs"))
    descriptor = font.get("/FontDescriptor")
    return bool(descriptor and any(k in descriptor.get_object()
                                   for k in ("/FontFile", "/FontFile2", "/FontFile3")))


def _validate_output(content, expected_cjk):
    if not content.startswith(b"%PDF-") or not content.rstrip().endswith(b"%%EOF"):
        raise NoticePDFError("PDF文件不完整")
    try:
        reader = PdfReader(io.BytesIO(content), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= 200:
            raise NoticePDFError("PDF无法打开或页数超出收费通知书范围")
        text = []
        fonts = []
        checked_forms = set()

        def inspect_resources(resources):
            if resources is None:
                return
            resolved = resources.get_object()
            if "/Font" in resolved:
                fonts.extend(resolved["/Font"].values())
            if "/XObject" in resolved:
                for ref in resolved["/XObject"].values():
                    item = ref.get_object()
                    key = id(item)
                    if item.get("/Subtype") == "/Form" and key not in checked_forms:
                        checked_forms.add(key)
                        inspect_resources(item.get("/Resources"))

        for page in reader.pages:
            if page.mediabox.width <= 0 or page.mediabox.height <= 0:
                raise NoticePDFError("PDF页面尺寸无效")
            inspect_resources(page.get("/Resources"))
            text.append(page.extract_text() or "")
        rendered = "".join(text)
        if not rendered.strip() or not fonts or not all(_embedded(font) for font in fonts):
            raise NoticePDFError("PDF缺少可检索文字或嵌入字体")
        if expected_cjk and not expected_cjk.intersection(rendered):
            raise NoticePDFError("PDF缺少原通知书的中文文字")
    except NoticePDFError:
        raise
    except Exception as exc:
        raise NoticePDFError("PDF结构或嵌入字体校验失败") from exc


def convert_docx(content: bytes) -> bytes:
    """Return verified PDF/A-2b bytes. Inputs, profile and output are isolated per call."""
    expected_cjk = _check_docx(content)
    if sys.platform != "linux" or not Path("/usr/bin/soffice").is_file():
        raise NoticePDFError("请使用已安装LibreOffice和Noto中文字体的ERP运行镜像")
    with _slot(), tempfile.TemporaryDirectory(prefix="mall-notice-pdf-") as tmp:
        work = Path(tmp)
        document = work / "notice.docx"
        document.write_bytes(content)
        document.chmod(0o400)
        profile = work / "profile"
        user = profile / "user"
        user.mkdir(parents=True)
        (user / "registrymodifications.xcu").write_text(
            '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
            '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
            '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>'
            '</item></oor:items>', encoding="utf-8")
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "TMPDIR": tmp, "LANG": "C.UTF-8",
               "LC_ALL": "C.UTF-8", "SAL_USE_VCLPLUGIN": "svp", "XDG_CACHE_HOME": str(work / "cache")}
        command = [sys.executable, "-I", str(WORKER), f"-env:UserInstallation={profile.as_uri()}",
                   "--headless", "--nologo", "--nodefault", "--norestore",
                   "--convert-to", PDF_FILTER, "--outdir", tmp, str(document)]
        with subprocess.Popen(command, cwd=tmp, env=env, start_new_session=True,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as process:
            try:
                result = process.wait(timeout=55)
            except BaseException as exc:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
                if isinstance(exc, subprocess.TimeoutExpired):
                    raise NoticePDFError("本次Word转PDF超时") from exc
                raise
        output = work / "notice.pdf"
        if result or not output.is_file() or not 0 < output.stat().st_size <= 32 * 1024**2:
            raise NoticePDFError("本机LibreOffice未生成有效PDF，请检查Word模板")
        pdf = output.read_bytes()
        _validate_output(pdf, expected_cjk)
        return pdf
