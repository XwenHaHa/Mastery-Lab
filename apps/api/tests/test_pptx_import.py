from __future__ import annotations

from app.db import SessionLocal
from app.db.models import Course, KnowledgePoint
from app.services.source_document import source_context

from test_pptx_parser import make_pptx

PPTX_MIME = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'


def test_pptx_upload_creates_slide_points_and_confirm_persists(client, tmp_path):
    path = make_pptx(tmp_path / '教学演示.pptx', with_image=True, empty_third=True)
    response = client.post('/api/v1/courses/upload', files={'file': ('教学演示.pptx', path.read_bytes(), PPTX_MIME)})
    assert response.status_code == 201, response.text
    course = response.json()['data']
    assert course['sourceType'] == 'pptx'
    assert course['status'] == 'draft'
    assert course['chapterCount'] == 1 and course['knowledgePointCount'] == 3
    preview = client.get(f"/api/v1/courses/{course['id']}/source-document").json()['data']
    assert preview['sourceType'] == 'pptx'
    assert [b['metadata']['slide_number'] for b in preview['blocks']] == [1, 2, 3]
    assert preview['blocks'][0]['content']['speaker_notes'] == '讲者备注'
    assert preview['blocks'][0]['material_refs']
    assert 'material_id' in preview['blocks'][0]['content']['images'][0]
    with SessionLocal() as db:
        stored = db.get(Course, course['id'])
        point_id = stored.chapters[0].knowledge_points[0].id
        point = db.get(KnowledgePoint, point_id)
        assert '幻灯片 1' in source_context(stored, point)
        assert '幻灯片 1' in point.content
        import re
        image_targets = re.findall(r'!\[[^\]]*\]\(([^)]+)\)', point.content)
        assert image_targets and image_targets[0].startswith('material://') and '；' not in image_targets[0]
        assert '[演讲者备注]' in point.content
    confirmed = client.post(f"/api/v1/courses/{course['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()['data']['status'] == 'active'


def test_ppt_extension_and_corrupt_pptx_are_rejected(client):
    old = client.post('/api/v1/courses/upload', files={'file': ('old.ppt', b'PK\x03\x04not-pptx', PPTX_MIME)})
    assert old.status_code == 415
    broken = client.post('/api/v1/courses/upload', files={'file': ('broken.pptx', b'PK\x03\x04broken', PPTX_MIME)})
    assert broken.status_code == 422
    assert '损坏' in broken.json()['message'] or '有效' in broken.json()['message']


def test_pptx_mismatched_signature_is_rejected_before_storage(client):
    response = client.post('/api/v1/courses/upload', files={'file': ('fake.pptx', b'not a zip package', PPTX_MIME)})
    assert response.status_code == 400
    assert '不匹配' in response.json()['message']


def test_generated_complex_fixture_uploads_notes_table_and_real_embedded_png(client):
    fixture = __import__('pathlib').Path(__file__).resolve().parents[3] / 'docs' / 'qa' / 'fixtures' / 'pptx' / '02-complex.pptx'
    response = client.post('/api/v1/courses/upload', files={'file': (fixture.name, fixture.read_bytes(), PPTX_MIME)})
    assert response.status_code == 201, response.text
    course = response.json()['data']
    page = client.get(f"/api/v1/courses/{course['id']}/source-document").json()['data']
    first = page['blocks'][0]['content']
    assert first['speaker_notes'].startswith('备注：')
    assert first['tables'][0]['cells'][0]['text'] == '阶段'
    assert page['blocks'][0]['material_refs']
    confirm = client.post(f"/api/v1/courses/{course['id']}/confirm")
    assert confirm.status_code == 200


def test_title_only_deck_counts_as_importable_lesson_content(client, tmp_path):
    path = make_pptx(tmp_path / 'titles.pptx', title_only=True)
    response = client.post('/api/v1/courses/upload', files={'file': (path.name, path.read_bytes(), PPTX_MIME)})
    assert response.status_code == 201, response.text
    assert response.json()['data']['knowledgePointCount'] == 2


def test_pptx_rejects_conflicting_mime_but_accepts_generic_binary(client, tmp_path):
    path = make_pptx(tmp_path / 'mime.pptx')
    mismatch = client.post('/api/v1/courses/upload', files={'file': (path.name, path.read_bytes(), 'text/plain')})
    assert mismatch.status_code == 400
    generic = client.post('/api/v1/courses/upload', files={'file': (path.name, path.read_bytes(), 'application/octet-stream')})
    assert generic.status_code == 201, generic.text



def test_long_pptx_context_keeps_speaker_notes_label_when_clipped():
    from types import SimpleNamespace
    from app.services.teaching_prompt import build_context_block

    course = SimpleNamespace(source_type='pptx', title='课件', description='')
    chapter = SimpleNamespace(title='章节', description='')
    point = SimpleNamespace(title='知识点', description='', content='正文段落。' * 300 + '\n[演讲者备注]\n' + '备注来源说明。' * 120)
    context = build_context_block(course, chapter, point, context_chars=800)
    assert '[演讲者备注]' in context
    assert context.index('[演讲者备注]') < context.index('备注来源说明。')
    assert '已截断' in context
