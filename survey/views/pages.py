"""Account page, privacy page and small technical endpoints."""
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST


@login_required
def account(request):
    return render(request, 'account/account.html', {'has_password': request.user.has_usable_password()})


@require_POST
@login_required
def delete_account(request):
    """Delete the account with its surveys. Asks for the password, or the username for Google accounts."""
    user = request.user
    proof = request.POST.get('confirmation', '')
    confirmed = user.check_password(proof) if user.has_usable_password() else proof.strip() == user.get_username()
    if not confirmed:
        messages.error(request, _("Not deleted: the confirmation is not correct."))
        return redirect('account')
    if user.is_superuser:
        messages.error(request, _("Administrator accounts can only be deleted from the admin site."))
        return redirect('account')
    logout(request)
    user.delete()
    messages.success(request, _("Your account and your surveys were deleted."))
    return redirect('account_login')


def privacy(request):
    return render(request, 'privacy.html')


def robots(request):
    """Keep surveys and private pages out of search engines."""
    lines = ['User-agent: *', 'Disallow: /survey/', 'Disallow: /responses', 'Disallow: /admin/', '']
    return HttpResponse('\n'.join(lines), content_type='text/plain')


@never_cache
def healthz(request):
    """For the monitoring of the host: 200 when the site and its database answer."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
    return HttpResponse('ok', content_type='text/plain')


def csrf_failure(request, reason=''):
    return render(request, '403.html', {'expired': True}, status=403)
