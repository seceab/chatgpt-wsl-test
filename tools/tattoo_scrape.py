from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import shutil
import sys
import time
import urllib.parse
import zipfile
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

import imagehash
import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps
from playwright.sync_api import sync_playwright

