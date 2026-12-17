from allauth.account.views import LoginView, SignupView


class RespondentLoginView(LoginView):
    template_name = 'account/login.html'
    extra_context = {'is_respondent': True}


class RespondentSignupView(SignupView):
    template_name = 'account/signup.html'
    extra_context = {'is_respondent': True}
