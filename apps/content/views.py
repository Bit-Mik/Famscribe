from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.common.security import creator_required
from apps.content.forms import PostForm
from apps.content.models import Post
from apps.content.services import is_video_upload, save_post


@creator_required
def post_dashboard_view(request):
    form = PostForm(
        request.POST if request.method == 'POST' else None,
        request.FILES or None,
        creator=request.creator,
    )
    if request.method == 'POST' and form.is_valid():
        try:
            save_post(request.creator, **form.cleaned_data)
            if is_video_upload(form.cleaned_data['media_file']):
                messages.info(request, 'Video queued. Your post will publish after processing.')
            else:
                messages.success(request, 'Post published.')
            return redirect('content:post_list')
        except ValidationError as error:
            form.add_error(None, error)
    page = Paginator(
        request.creator.posts.select_related('tier', 'video_job').order_by('-created_at'), 30
    ).get_page(request.GET.get('page'))
    return render(
        request, 'content/dashboard_posts.html', {'form': form, 'posts': page, 'page_obj': page}
    )


@creator_required
def post_edit_view(request, post_id):
    post = get_object_or_404(
        Post.objects.select_related('video_job'), pk=post_id, creator=request.creator
    )
    job = getattr(post, 'video_job', None)
    initial = None
    if job and job.status == job.Status.FAILED:
        initial = {field: job.draft[field] for field in ('title', 'body', 'public_teaser')}
        initial['tier'] = job.draft['tier_id']
    form = PostForm(
        request.POST if request.method == 'POST' else None,
        request.FILES or None,
        instance=post,
        creator=request.creator,
        initial=initial,
    )
    if request.method == 'POST' and form.is_valid():
        try:
            save_post(request.creator, post=post, **form.cleaned_data)
            if is_video_upload(form.cleaned_data['media_file']):
                messages.info(request, 'Video queued. Your changes will publish after processing.')
            else:
                messages.success(request, 'Post updated.')
            return redirect('content:post_list')
        except ValidationError as error:
            form.add_error(None, error)
    return render(request, 'content/dashboard_post_edit.html', {'form': form, 'post': post})


@creator_required
@require_POST
def post_delete_view(request, post_id):
    post = get_object_or_404(Post, pk=post_id, creator=request.creator)
    post.delete()
    messages.success(request, 'Post deleted.')
    return redirect('content:post_list')
