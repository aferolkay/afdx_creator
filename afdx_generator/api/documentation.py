"""Create and serve a single self-contained network document."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..codegen.context import GenerationError, assemble
from ..codegen.documentation import render_documentation
from ..storage.paths import generation_directory
from .projects import get_project_or_404

router = APIRouter(prefix="/api/projects", tags=["documentation"])


def _document_path(project):
    return generation_directory(project) / "docs" / f"{project.ned_network_name}_documentation.html"


@router.post("/{project_id}/documentation")
def create_documentation(project_id: str):
    project = get_project_or_404(project_id)
    try:
        context = assemble(project)
    except GenerationError as exc:
        raise HTTPException(status_code=400, detail={"problems": exc.problems})
    try:
        files = render_documentation(context)
        path = _document_path(project)
        path.parent.mkdir(parents=True, exist_ok=True)
        for filename, content in files.items():
            (path.parent / filename).write_bytes(content)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Could not write documentation: {exc}")
    return {
        "directory": str(path.parent), "filename": path.name, "files": list(files),
        "url": f"/api/projects/{project.id}/documentation",
        "warnings": context.warnings,
    }


@router.get("/{project_id}/documentation")
def get_documentation(project_id: str, download: bool = False):
    path = _document_path(get_project_or_404(project_id))
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Create documentation for this project first.")
    return FileResponse(
        path, media_type="text/html", filename=path.name,
        content_disposition_type="attachment" if download else "inline",
        headers={"Cache-Control": "no-store"},
    )
