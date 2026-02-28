"""
WSGI entry point for Apache mod_wsgi deployment
This file is executed by mod_wsgi to launch the Flask application
"""

import sys
import os
from pathlib import Path

# Add application directory to Python path
app_dir = Path(__file__).parent.absolute()
sys.path.insert(0, str(app_dir))

# Activate virtual environment (if using one)
# Uncomment and modify path if using virtualenv
# activate_this = '/path/to/venv/bin/activate_this.py'
# with open(activate_this) as f:
#     exec(f.read(), {'__file__': activate_this})

# Set environment to production
os.environ['FLASK_ENV'] = 'production'

# Import Flask application
from app import app as application

# Optional: Configure logging for production
import logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(str(app_dir / 'system.log')),
        logging.StreamHandler()
    ]
)

# Application is now available as 'application' for mod_wsgi
