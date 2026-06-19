from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q
from django.utils import timezone
from .models import Post, Like, Comment, Follow, Profile, Status, StatusView

def get_liked_posts(user):
    return list(Like.objects.filter(user=user).values_list('post_id', flat=True))

def get_active_statuses(user):
    following_ids = Follow.objects.filter(follower=user).values_list('following_id', flat=True)
    ids = list(following_ids) + [user.id]
    return Status.objects.filter(user_id__in=ids, expires_at__gt=timezone.now()).select_related('user', 'user__profile')

def home(request):
    if not request.user.is_authenticated:
        return redirect('login')
    following_ids = list(Follow.objects.filter(follower=request.user).values_list('following_id', flat=True))
    posts = Post.objects.filter(
        Q(user=request.user) | Q(user_id__in=following_ids)
    ).select_related('user', 'user__profile').prefetch_related(
        'likes', 'comments', 'comments__user', 'comments__user__profile'
    )
    liked_posts = get_liked_posts(request.user)
    suggestions = User.objects.exclude(id=request.user.id).exclude(id__in=following_ids).select_related('profile')[:5]
    statuses = get_active_statuses(request.user)
    # group by user, keep latest per user — include own status too
    seen_users = set()
    status_list = []
    for s in statuses:
        if s.user_id not in seen_users:
            seen_users.add(s.user_id)
            viewed = StatusView.objects.filter(status=s, viewer=request.user).exists()
            is_own = s.user_id == request.user.id
            status_list.append({'status': s, 'viewed': viewed, 'is_own': is_own})
    return render(request, 'home.html', {
        'posts': posts,
        'liked_posts': liked_posts,
        'suggestions': suggestions,
        'status_list': status_list,
    })

def register_view(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        if User.objects.filter(username=username).exists():
            messages.error(request, 'Username already taken.')
        else:
            user = User.objects.create_user(username=username, password=password)
            Profile.objects.create(user=user)
            messages.success(request, 'Account created! Please log in.')
            return redirect('login')
    return render(request, 'register.html')

def login_view(request):
    if request.method == 'POST':
        user = authenticate(request, username=request.POST['username'], password=request.POST['password'])
        if user:
            login(request, user)
            return redirect('home')
        messages.error(request, 'Invalid credentials.')
    return render(request, 'login.html')

def logout_view(request):
    logout(request)
    return redirect('login')

@login_required
def create_post(request):
    if request.method == 'POST':
        caption = request.POST.get('caption', '').strip()
        image = request.FILES.get('image')
        video = request.FILES.get('video')
        if caption or image or video:
            Post.objects.create(user=request.user, caption=caption, image=image, video=video)
        return redirect('home')
    return render(request, 'create_post.html')

@login_required
def delete_post(request, post_id):
    post = get_object_or_404(Post, id=post_id, user=request.user)
    post.delete()
    return redirect(request.META.get('HTTP_REFERER', '/'))

@login_required
def like_post(request, post_id):
    post = get_object_or_404(Post, id=post_id)
    like, created = Like.objects.get_or_create(user=request.user, post=post)
    if not created:
        like.delete()
    referer = request.META.get('HTTP_REFERER', '/')
    return redirect(referer)

@login_required
def add_comment(request, post_id):
    post = get_object_or_404(Post, id=post_id)
    text = request.POST.get('text', '').strip()
    if text:
        Comment.objects.create(user=request.user, post=post, text=text)
    referer = request.META.get('HTTP_REFERER', '/')
    return redirect(referer)

@login_required
def post_detail(request, post_id):
    post = get_object_or_404(Post, id=post_id)
    liked_posts = get_liked_posts(request.user)
    return render(request, 'post_detail.html', {'post': post, 'liked_posts': liked_posts})

@login_required
def profile_view(request, username):
    profile_user = get_object_or_404(User, username=username)
    posts = Post.objects.filter(user=profile_user).prefetch_related('likes', 'comments')
    is_following = Follow.objects.filter(follower=request.user, following=profile_user).exists()
    followers_count = profile_user.followers.count()
    following_count = profile_user.following.count()
    liked_posts = get_liked_posts(request.user)
    user_statuses = Status.objects.filter(user=profile_user, expires_at__gt=timezone.now())
    return render(request, 'profile.html', {
        'profile_user': profile_user,
        'posts': posts,
        'is_following': is_following,
        'followers_count': followers_count,
        'following_count': following_count,
        'liked_posts': liked_posts,
        'user_statuses': user_statuses,
    })

@login_required
def edit_profile(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    if request.method == 'POST':
        profile.bio = request.POST.get('bio', '')
        if 'avatar' in request.FILES:
            profile.avatar = request.FILES['avatar']
        profile.save()
        return redirect('profile', username=request.user.username)
    return render(request, 'edit_profile.html', {'profile': profile})

@login_required
def follow_user(request, username):
    target = get_object_or_404(User, username=username)
    if target != request.user:
        follow, created = Follow.objects.get_or_create(follower=request.user, following=target)
        if not created:
            follow.delete()
    return redirect(request.META.get('HTTP_REFERER', '/'))

def search_view(request):
    query = request.GET.get('q', '').strip()
    users = []
    if query:
        users = User.objects.filter(username__icontains=query).select_related('profile').exclude(id=request.user.id if request.user.is_authenticated else 0)
        following_ids = []
        if request.user.is_authenticated:
            following_ids = list(Follow.objects.filter(follower=request.user).values_list('following_id', flat=True))
        users = [{'user': u, 'is_following': u.id in following_ids} for u in users]
    return render(request, 'search.html', {'users': users, 'query': query})

@login_required
def settings_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'change_password':
            old_pw = request.POST.get('old_password')
            new_pw = request.POST.get('new_password')
            if request.user.check_password(old_pw):
                request.user.set_password(new_pw)
                request.user.save()
                messages.success(request, 'Password changed. Please log in again.')
                return redirect('login')
            else:
                messages.error(request, 'Current password is incorrect.')
        elif action == 'delete_account':
            request.user.delete()
            return redirect('register')
    return render(request, 'settings.html', {'profile': profile})

# ── STATUS VIEWS ──────────────────────────────────────────
@login_required
def create_status(request):
    if request.method == 'POST':
        text = request.POST.get('text', '').strip()
        image = request.FILES.get('image')
        bg_color = request.POST.get('bg_color', '#0866ff')
        if text or image:
            Status.objects.create(user=request.user, text=text, image=image, bg_color=bg_color)
            messages.success(request, 'Status posted! It will disappear in 24 hours.')
        return redirect('home')
    return render(request, 'create_status.html')

@login_required
def view_status(request, status_id):
    status = get_object_or_404(Status, id=status_id)
    if not status.is_active:
        messages.error(request, 'This status has expired.')
        return redirect('home')
    StatusView.objects.get_or_create(status=status, viewer=request.user)
    # get all statuses from same user that are still active
    all_statuses = Status.objects.filter(user=status.user, expires_at__gt=timezone.now())
    return render(request, 'view_status.html', {
        'status': status,
        'all_statuses': all_statuses,
        'views_count': status.views.count(),
        'is_owner': status.user == request.user,
    })

@login_required
def delete_status(request, status_id):
    status = get_object_or_404(Status, id=status_id, user=request.user)
    status.delete()
    return redirect('home')
