import logging


logger = logging.getLogger(__name__)

try:
    from app import create_app, socketio

    app = create_app()
except Exception as exc:
    logger.error('Flask application startup failed (%s)', type(exc).__name__)
    raise


if __name__ == '__main__':
    socketio.run(app, debug=False, use_reloader=False, host='0.0.0.0', port=3000)
