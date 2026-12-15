"""터미널 명령 (flask <명령>). app.py에서 등록해요.

  flask reindex           RAG 조각을 모두 지우고 처음부터 다시 만들어요
  flask reindex --failed  임베딩이 없는 조각만 다시 임베딩해요
  flask reindex --discussions  GitHub 토론 조각만 맞춰요 (바뀐 토론만 다시 만들어요)
  flask sample-data          샘플 데이터를 넣어요 (개발용)
  flask sample-data --clear  샘플 데이터만 지워요
"""
import click

import sample_data
from services import github_discussions, rag


def register_commands(app):
    @app.cli.command("reindex")
    @click.option("--failed", is_flag=True, help="임베딩이 없는 조각만 다시 만들어요.")
    @click.option("--discussions", is_flag=True, help="GitHub 토론 조각만 맞춰요.")
    def reindex(failed, discussions):
        """RAG 조각(chunks)을 다시 만들어요."""
        if discussions:
            try:
                result = rag.reindex_discussions()
            except github_discussions.DiscussionsError as e:
                raise click.ClickException(f"GitHub 토론을 읽지 못했어요: {e}") from None
            click.echo(f"GitHub 토론 {result['discussions']}개 중 바뀐 것 {result['changed']}개를 다시 만들고, "
                       f"사라진 것 {result['removed']}개의 조각을 지웠어요.")
            click.echo(f"만든 조각: {result['chunks']}개, 임베딩 성공: {result['embedded']}개")
        else:
            result = rag.reindex_failed() if failed else rag.reindex_all()
            target = "임베딩이 없던 조각" if failed else "만든 조각"
            click.echo(f"{target}: {result['chunks']}개, 임베딩 성공: {result['embedded']}개")
            if "discussions" in result:
                if result["discussions"] is None:
                    click.echo(f"GitHub 토론은 건너뛰었어요: {result['discussion_error']} 전에 만든 토론 조각은 그대로 둬요.")
                else:
                    click.echo(f"GitHub 토론 {result['discussions']}개도 함께 만들었어요.")
        if result["chunks"] and result["embedded"] < result["chunks"]:
            click.echo("임베딩하지 못한 조각이 있어요. .env의 OPENAI_API_KEY와 OPENAI_EMBED_MODEL을 "
                       "확인하고 'flask reindex --failed'로 다시 만들어 주세요.")

    @app.cli.command("sample-data")
    @click.option("--clear", is_flag=True, help="샘플 데이터만 지워요.")
    def sample_data_command(clear):
        """개발용 샘플 데이터를 넣거나 지우고, RAG 조각을 다시 만들어요."""
        labels = {"sprints": "스프린트", "posts": "회고 글", "comments": "댓글", "core_times": "코어타임"}
        try:
            result = sample_data.clear() if clear else sample_data.insert()
        except sample_data.SampleDataError as e:
            raise click.ClickException(str(e)) from None
        action = "지웠어요" if clear else "넣었어요"
        click.echo(f"샘플 데이터를 {action}: " + ", ".join(f"{labels[k]} {v}개" for k, v in result.items()))
        indexed = rag.reindex_all()
        click.echo(f"RAG 조각을 다시 만들었어요: {indexed['chunks']}개 (임베딩 성공 {indexed['embedded']}개)")
