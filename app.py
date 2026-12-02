from libs.init.init_app import create_app


app = create_app()

# this will not run if using gunicorn and that's okay
# gunicorn will handle this for us
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
