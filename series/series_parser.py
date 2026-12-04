# series/series_parser.py
import re
import asyncio
from collections import defaultdict

def parse_series_info(filename):
    """
    Parse season and episode information from filename.
    Supports formats: S01E01, s01e01, S1 E1, S01-E01, S01E(01-04), etc.
    """
    # Clean filename
    name = str(filename).strip()
    
    # Pattern to find season and episode
    patterns = [
        # S01E01, S01E(01-04), S01E1
        r'(?i)[Ss](\d{1,2})[Ee]\(?(\d{1,2}(?:-\d{1,2})?)\)?',
        # S01-E01, S01 E01
        r'(?i)[Ss](\d{1,2})[- ]?[Ee](\d{1,2})',
        # Season 1 Episode 1, Season 01 Episode 01
        r'(?i)season\s*(\d{1,2})\s*episode\s*(\d{1,2})',
        # Episode 1 Season 1
        r'(?i)episode\s*(\d{1,2})\s*season\s*(\d{1,2})',
        # S1E1, S01E01
        r'(?i)[Ss](\d{1,2})[Ee](\d{1,2})',
        # Ep 01, Episode 01 (season might be missing)
        r'(?i)(?:ep|episode)\s*(\d{1,3})',
        # S01 (season only)
        r'(?i)[Ss](\d{1,2})(?![0-9])',
    ]
    
    result = {
        'season': None,
        'episode': None,
        'episode_range': None,
        'episodes': [],
        'season_only': False
    }
    
    for pattern in patterns:
        match = re.search(pattern, name)
        if match:
            groups = match.groups()
            if len(groups) >= 2:
                season = int(groups[0])
                episode_str = groups[1]
                
                # Check if it's a range (e.g., 01-04)
                if '-' in str(episode_str):
                    start, end = episode_str.split('-')
                    result['episode_range'] = (int(start), int(end))
                    result['episodes'] = list(range(int(start), int(end) + 1))
                else:
                    result['episode'] = int(episode_str)
                    result['episodes'] = [int(episode_str)]
                
                result['season'] = season
                return result
            elif len(groups) == 1:
                # Season only (no episode)
                result['season'] = int(groups[0])
                result['season_only'] = True
                return result
    
    return result

def parse_series_title(filename):
    """Extract series title by removing season/episode info"""
    name = str(filename).strip()
    
    # Remove common patterns
    patterns_to_remove = [
        r'(?i)[Ss]\d{1,2}[Ee]\(?\d{1,2}(?:-\d{1,2})?\)?',
        r'(?i)[Ss]\d{1,2}[- ]?[Ee]\d{1,2}',
        r'(?i)season\s*\d{1,2}\s*episode\s*\d{1,2}',
        r'(?i)episode\s*\d{1,2}\s*season\s*\d{1,2}',
        r'(?i)[Ss]\d{1,2}[Ee]\d{1,2}',
        r'(?i)ep(?:isode)?\s*\d{1,3}',
        r'(?i)[Ss]\d{1,2}(?![0-9])',
        r'\b(1080p|720p|480p|2160p|4k)\b',
        r'\b(hindi|tamil|telugu|malayalam|english|kannada|punjabi)\b',
        r'[\(\[]\d{4}[\)\]]',
        r'[\.\-_]\s*',
    ]
    
    title = name
    for pattern in patterns_to_remove:
        title = re.sub(pattern, '', title, flags=re.IGNORECASE)
    
    # Clean up
    title = re.sub(r'[\.\-_]', ' ', title)
    title = re.sub(r'\s+', ' ', title).strip()
    
    return title
