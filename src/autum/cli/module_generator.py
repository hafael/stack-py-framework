from dataclasses import dataclass
from pathlib import Path
import re


@dataclass(frozen=True)
class ModuleNames:
    pascal: str
    pascal_plural: str
    snake: str
    snake_plural: str
    kebab: str
    kebab_plural: str


def _pluralize(word: str) -> str:
    if word.endswith("y") and len(word) > 1 and word[-2] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("s", "x", "z", "ch", "sh")):
        return word + "es"
    return word + "s"


def parse_module_names(raw_name: str) -> ModuleNames:
    """Convert any resource name (Note, BlogPost, blog_post, blog-post) into consistent variants."""
    cleaned = raw_name.strip()
    s1 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", cleaned)
    snake = re.sub(r"[^a-zA-Z0-9]+", "_", s1).strip("_").lower()
    if not snake:
        raise ValueError("Module name must contain alphanumeric characters.")

    parts = [p for p in snake.split("_") if p]
    pascal = "".join(p.capitalize() for p in parts)
    snake_plural = "_".join([*parts[:-1], _pluralize(parts[-1])])
    pascal_plural = "".join(p.capitalize() for p in snake_plural.split("_"))
    kebab = snake.replace("_", "-")
    kebab_plural = snake_plural.replace("_", "-")

    return ModuleNames(
        pascal=pascal,
        pascal_plural=pascal_plural,
        snake=snake,
        snake_plural=snake_plural,
        kebab=kebab,
        kebab_plural=kebab_plural,
    )


def _render_model(n: ModuleNames) -> str:
    return f'''from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


class {n.pascal}(Base):
    __tablename__ = "{n.snake_plural}"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )
'''


def _render_schema(n: ModuleNames) -> str:
    return f'''from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class {n.pascal}Base(BaseModel):
    title: str
    content: Optional[str] = None


class {n.pascal}Create({n.pascal}Base):
    pass


class {n.pascal}Update(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None


class {n.pascal}Response({n.pascal}Base):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    created_at: datetime
    updated_at: datetime
'''


def _render_repository(n: ModuleNames) -> str:
    return f'''from typing import List

from autum.repositories import BaseRepository
from sqlalchemy.orm import Session

from ..models_{n.snake} import {n.pascal}
from ..schemas_{n.snake} import {n.pascal}Create, {n.pascal}Update


class {n.pascal}Repository(BaseRepository[{n.pascal}, {n.pascal}Create, {n.pascal}Update]):
    def __init__(self) -> None:
        super().__init__({n.pascal})

    def get_multi_by_owner(
        self, db: Session, *, user_id: int, skip: int = 0, limit: int = 100
    ) -> List[{n.pascal}]:
        return (
            db.query({n.pascal})
            .filter({n.pascal}.user_id == user_id)
            .order_by({n.pascal}.created_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

    def create_for_owner(
        self, db: Session, *, obj_in: {n.pascal}Create, user_id: int
    ) -> {n.pascal}:
        db_obj = {n.pascal}(**obj_in.model_dump(), user_id=user_id)
        db.add(db_obj)
        db.commit()
        db.refresh(db_obj)
        return db_obj


{n.snake}_repository = {n.pascal}Repository()
'''


def _render_service(n: ModuleNames) -> str:
    return f'''from typing import List

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models_{n.snake} import {n.pascal}
from ..repositories.{n.snake}_repository import {n.pascal}Repository, {n.snake}_repository
from ..schemas_{n.snake} import {n.pascal}Create, {n.pascal}Update


class {n.pascal}Service:
    def __init__(self, repo: {n.pascal}Repository) -> None:
        self.repo = repo

    def list_items(
        self, db: Session, *, user_id: int, skip: int = 0, limit: int = 100
    ) -> List[{n.pascal}]:
        return self.repo.get_multi_by_owner(db, user_id=user_id, skip=skip, limit=limit)

    def create_item(
        self, db: Session, *, user_id: int, obj_in: {n.pascal}Create
    ) -> {n.pascal}:
        return self.repo.create_for_owner(db, obj_in=obj_in, user_id=user_id)

    def get_owned_item(self, db: Session, *, item_id: int, user_id: int) -> {n.pascal}:
        item = self.repo.get(db, item_id)
        if not item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="{n.pascal} not found",
            )
        if item.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access this resource",
            )
        return item

    def update_item(
        self, db: Session, *, item_id: int, user_id: int, obj_in: {n.pascal}Update
    ) -> {n.pascal}:
        item = self.get_owned_item(db, item_id=item_id, user_id=user_id)
        return self.repo.update(db, db_obj=item, obj_in=obj_in)

    def delete_item(self, db: Session, *, item_id: int, user_id: int) -> None:
        self.get_owned_item(db, item_id=item_id, user_id=user_id)
        self.repo.remove(db, id=item_id)


{n.snake}_service = {n.pascal}Service({n.snake}_repository)
'''


def _render_router(n: ModuleNames) -> str:
    return f'''from typing import Any, List

from autum.auth.deps import get_current_user
from autum.database import get_db
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from ..schemas_{n.snake} import {n.pascal}Create, {n.pascal}Response, {n.pascal}Update
from ..services.{n.snake}_service import {n.pascal}Service, {n.snake}_service

router = APIRouter(prefix="/{n.kebab_plural}", tags=["{n.pascal_plural}"])


def get_service() -> {n.pascal}Service:
    return {n.snake}_service


@router.get("", response_model=List[{n.pascal}Response])
def list_{n.snake_plural}(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user),
    service: {n.pascal}Service = Depends(get_service),
):
    return service.list_items(db, user_id=current_user.id, skip=skip, limit=limit)


@router.post("", response_model={n.pascal}Response, status_code=status.HTTP_201_CREATED)
def create_{n.snake}(
    item_in: {n.pascal}Create,
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user),
    service: {n.pascal}Service = Depends(get_service),
):
    return service.create_item(db, user_id=current_user.id, obj_in=item_in)


@router.get("/{{item_id}}", response_model={n.pascal}Response)
def get_{n.snake}(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user),
    service: {n.pascal}Service = Depends(get_service),
):
    return service.get_owned_item(db, item_id=item_id, user_id=current_user.id)


@router.put("/{{item_id}}", response_model={n.pascal}Response)
def update_{n.snake}(
    item_id: int,
    item_in: {n.pascal}Update,
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user),
    service: {n.pascal}Service = Depends(get_service),
):
    return service.update_item(db, item_id=item_id, user_id=current_user.id, obj_in=item_in)


@router.delete("/{{item_id}}", status_code=status.HTTP_204_NO_CONTENT)
def delete_{n.snake}(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user),
    service: {n.pascal}Service = Depends(get_service),
):
    service.delete_item(db, item_id=item_id, user_id=current_user.id)
'''


def _render_backend_test(n: ModuleNames) -> str:
    return f'''def test_{n.snake}_crud_lifecycle(client):
    reg = client.post(
        "/auth/register",
        json={{
            "username": "{n.snake}_owner",
            "email": "{n.snake}_owner@example.com",
            "password": "testpassword123",
        }},
    )
    assert reg.status_code == 200

    login = client.post(
        "/auth/login",
        data={{"username": "{n.snake}_owner", "password": "testpassword123"}},
    )
    assert login.status_code == 200
    headers = {{"Authorization": f"Bearer {{login.json()['access_token']}}"}}

    created = client.post(
        "/{n.kebab_plural}",
        json={{"title": "Sample {n.pascal}", "content": "Hello world"}},
        headers=headers,
    )
    assert created.status_code == 201
    item_id = created.json()["id"]

    listed = client.get("/{n.kebab_plural}", headers=headers)
    assert listed.status_code == 200
    assert any(item["id"] == item_id for item in listed.json())

    updated = client.put(
        f"/{n.kebab_plural}/{{item_id}}",
        json={{"title": "Updated {n.pascal}"}},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated {n.pascal}"

    deleted = client.delete(f"/{n.kebab_plural}/{{item_id}}", headers=headers)
    assert deleted.status_code == 204
'''


def _render_frontend_view(n: ModuleNames) -> str:
    return f'''<script setup lang="ts">
import {{ ref, onMounted }} from 'vue'
import api from '../services/api'
import toastService from '../services/toastService'
import BaseButton from '../components/ui/BaseButton.vue'
import BaseInput from '../components/ui/BaseInput.vue'

interface {n.pascal}Item {{
  id: number
  title: string
  content?: string | null
  created_at: string
}}

const items = ref<{n.pascal}Item[]>([])
const isLoading = ref(true)
const isSaving = ref(false)
const title = ref('')
const content = ref('')

const fetchItems = async () => {{
  isLoading.value = true
  try {{
    const res = await api.get('/{n.kebab_plural}')
    items.value = res.data
  }} catch {{
    toastService.error('Failed to load {n.pascal_plural}')
  }} finally {{
    isLoading.value = false
  }}
}}

const createItem = async () => {{
  if (!title.value.trim()) return
  isSaving.value = true
  try {{
    await api.post('/{n.kebab_plural}', {{ title: title.value, content: content.value || null }})
    title.value = ''
    content.value = ''
    toastService.success('{n.pascal} created!')
    await fetchItems()
  }} catch {{
    toastService.error('Failed to create {n.pascal}')
  }} finally {{
    isSaving.value = false
  }}
}}

const deleteItem = async (id: number) => {{
  try {{
    await api.delete(`/{n.kebab_plural}/${{id}}`)
    toastService.success('{n.pascal} deleted!')
    await fetchItems()
  }} catch {{
    toastService.error('Failed to delete {n.pascal}')
  }}
}}

onMounted(fetchItems)
</script>

<template>
  <div class="min-h-screen bg-[var(--bg-color)] py-12 px-4 sm:px-8">
    <div class="max-w-4xl mx-auto space-y-8">
      <header>
        <h1 class="text-3xl font-extrabold text-[var(--text-color)] tracking-tight">{n.pascal_plural}</h1>
      </header>

      <form @submit.prevent="createItem" class="bg-[var(--card-bg)] p-6 rounded-3xl border border-[var(--border-color)] space-y-4">
        <BaseInput label="Title" v-model="title" placeholder="Enter title..." required />
        <BaseInput label="Content" v-model="content" placeholder="Optional content..." />
        <BaseButton type="submit" :loading="isSaving">Create {n.pascal}</BaseButton>
      </form>

      <div v-if="isLoading" class="text-center py-10 text-[var(--text-muted)]">Loading...</div>
      <div v-else class="space-y-4">
        <div
          v-for="item in items"
          :key="item.id"
          class="bg-[var(--card-bg)] p-6 rounded-2xl border border-[var(--border-color)] flex items-start justify-between gap-4"
        >
          <div>
            <h3 class="font-bold text-[var(--text-color)]">{{{{ item.title }}}}</h3>
            <p v-if="item.content" class="text-sm text-[var(--text-muted)] mt-1">{{{{ item.content }}}}</p>
          </div>
          <BaseButton variant="danger" size="sm" @click="deleteItem(item.id)">Delete</BaseButton>
        </div>
      </div>
    </div>
  </div>
</template>
'''


def _register_backend_router(main_py: Path, n: ModuleNames) -> None:
    if not main_py.exists():
        return
    content = main_py.read_text(encoding="utf-8")
    import_line = f"from .routers import {n.snake} as {n.snake}_router"
    include_line = f"app.include_router({n.snake}_router.router)"
    if include_line in content:
        return

    marker = "# [autum:routers]"
    if marker in content:
        content = content.replace(
            marker,
            f"{import_line}\n{include_line}\n{marker}",
            1,
        )
        main_py.write_text(content, encoding="utf-8")


def _register_frontend_route(router_ts: Path, n: ModuleNames) -> None:
    if not router_ts.exists():
        return
    content = router_ts.read_text(encoding="utf-8")
    route_path = f"path: '/{n.kebab_plural}'"
    if route_path in content:
        return

    marker = "// [autum:routes]"
    if marker in content:
        snippet = (
            "    {\n"
            f"      path: '/{n.kebab_plural}',\n"
            f"      name: '{n.kebab_plural}',\n"
            f"      component: () => import('../views/{n.pascal_plural}View.vue'),\n"
            "      meta: { requiresAuth: true }\n"
            "    },\n"
            f"    {marker}"
        )
        content = content.replace(marker, snippet, 1)
        router_ts.write_text(content, encoding="utf-8")


def generate_module(root: Path, raw_name: str, api_only: bool = False) -> list[Path]:
    n = parse_module_names(raw_name)
    created_files: list[Path] = []

    backend_app = root / "backend" / "app"
    files_to_write: dict[Path, str] = {
        backend_app / f"models_{n.snake}.py": _render_model(n),
        backend_app / f"schemas_{n.snake}.py": _render_schema(n),
        backend_app / "repositories" / f"{n.snake}_repository.py": _render_repository(n),
        backend_app / "services" / f"{n.snake}_service.py": _render_service(n),
        backend_app / "routers" / f"{n.snake}.py": _render_router(n),
        backend_app / "tests" / f"test_{n.snake}.py": _render_backend_test(n),
    }

    if not api_only:
        files_to_write[
            root / "frontend" / "src" / "views" / f"{n.pascal_plural}View.vue"
        ] = _render_frontend_view(n)

    for path, content in files_to_write.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        created_files.append(path)

    _register_backend_router(backend_app / "main.py", n)
    if not api_only:
        _register_frontend_route(root / "frontend" / "src" / "router" / "index.ts", n)

    return created_files
