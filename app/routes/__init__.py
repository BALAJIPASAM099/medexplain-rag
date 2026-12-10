from app.routes import api, auth, errors, pages


def register(app):
    app.register_blueprint(pages.bp)
    app.register_blueprint(auth.bp)
    app.register_blueprint(api.bp)
    errors.register(app)
