"""Word (.docx) register handbook backend."""

from .emitter import build_document, docx_filename, generate_docx

__all__ = ["build_document", "docx_filename", "generate_docx"]
