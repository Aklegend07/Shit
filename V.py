import os
import time
import asyncio
import json
import paramiko
import random
import string
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes, CallbackQueryHandler, MessageHandler, filters
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from datetime import datetime
import threading

# ==================== CONFIG ====================
TELEGRAM_TOKEN = "8668118069:AAFaGBYJO58sqnvlIpfjkQSr3tWizh85BxI"  # Apna token daalein
ADMIN_ID = 6231731308 # Apna admin ID daalein
VPS_FILE = "vps_servers.json"
APPROVED_FILE = "approved_users.json"
CONFIG_FILE = "config.json"
KEYS_FILE = "generated_keys.json"
REDEEM_LOG_FILE = "redeem_log.json"
COOLDOWN_FILE = "cooldown_tracker.json"  # New file to track user cooldowns

# Global variables
vps_servers = []
is_attack_running = False
current_attack_id = None
current_attack_end_time = None
attack_cooldown = 0
max_attack_duration = 300
attack_threads = 100
last_attack_time = None
last_attack_by = None  # Track who started the attack
user_sessions = {}
upload_session = {}

# Cooldown tracking for each user
user_cooldowns = {}  # {user_id: last_attack_time}

# Approved users structure: {user_id: {"expiry": timestamp, "type": "user/group", "added_by": admin_id}}
approved_users = {}

# Keys structure: {key: {"duration": seconds, "created_by": admin_id, "created_at": timestamp, "used_by": None or user_id, "used_at": None or timestamp, "active": True}}
generated_keys = {}

# Redeem log: [{key: "", user_id: "", username: "", redeemed_at: "", duration: ""}]
redeem_log = []

# ==================== LOAD/SAVE FUNCTIONS ====================
def load_data():
    global vps_servers, approved_users, attack_cooldown, max_attack_duration, attack_threads, generated_keys, redeem_log, user_cooldowns
    
    # Load VPS
    if os.path.exists(VPS_FILE):
        try:
            with open(VPS_FILE, 'r') as f:
                vps_servers = json.load(f)
        except:
            vps_servers = []
    
    # Load approved users
    if os.path.exists(APPROVED_FILE):
        try:
            with open(APPROVED_FILE, 'r') as f:
                approved_users = json.load(f)
                approved_users = {int(k) if k.isdigit() else k: v for k, v in approved_users.items()}
        except:
            approved_users = {}
    
    # Load config
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                config = json.load(f)
                attack_cooldown = config.get('cooldown', 0)
                max_attack_duration = config.get('max_duration', 300)
                attack_threads = config.get('threads', 100)
        except:
            pass
    
    # Load keys
    if os.path.exists(KEYS_FILE):
        try:
            with open(KEYS_FILE, 'r') as f:
                generated_keys = json.load(f)
        except:
            generated_keys = {}
    
    # Load redeem log
    if os.path.exists(REDEEM_LOG_FILE):
        try:
            with open(REDEEM_LOG_FILE, 'r') as f:
                redeem_log = json.load(f)
        except:
            redeem_log = []
    
    # Load user cooldowns
    if os.path.exists(COOLDOWN_FILE):
        try:
            with open(COOLDOWN_FILE, 'r') as f:
                user_cooldowns = json.load(f)
                # Convert string keys to int
                user_cooldowns = {int(k): v for k, v in user_cooldowns.items()}
        except:
            user_cooldowns = {}

def save_data():
    with open(VPS_FILE, 'w') as f:
        json.dump(vps_servers, f, indent=2)
    
    with open(APPROVED_FILE, 'w') as f:
        json.dump(approved_users, f, indent=2)
    
    config = {
        'cooldown': attack_cooldown,
        'max_duration': max_attack_duration,
        'threads': attack_threads
    }
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f, indent=2)
    
    with open(KEYS_FILE, 'w') as f:
        json.dump(generated_keys, f, indent=2)
    
    with open(REDEEM_LOG_FILE, 'w') as f:
        json.dump(redeem_log, f, indent=2)
    
    # Save user cooldowns
    with open(COOLDOWN_FILE, 'w') as f:
        json.dump(user_cooldowns, f, indent=2)

# Initial load
load_data()

# ==================== BANNER ====================
BANNER = """
ðŸ”¥ MULTI-VPS DDOS ATTACK SYSTEM v3.0     
ðŸ‘‘ Owner: @SIDIKI_MUSTAFA_92 ðŸ‘‘                 
"""

# Colors for terminal
G = '\033[92m'
Y = '\033[93m'
C = '\033[96m'
R = '\033[0m'
P = '\033[95m'

# ==================== KEY GENERATION FUNCTIONS ====================
def generate_key(prefix="DDOS"):
    """Generate random key with prefix"""
    random_part = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
    return f"{prefix}-{random_part}"

def parse_duration(duration_str):
    """Parse duration string like 1h, 2d, 3w, 1mo"""
    try:
        if duration_str.endswith('h'):
            return int(duration_str[:-1]) * 3600
        elif duration_str.endswith('d'):
            return int(duration_str[:-1]) * 86400
        elif duration_str.endswith('w'):
            return int(duration_str[:-1]) * 604800
        elif duration_str.endswith('mo'):
            return int(duration_str[:-2]) * 2592000
        else:
            return int(duration_str) * 3600
    except:
        return None

def format_duration(seconds):
    """Convert seconds to readable format"""
    if seconds < 60:
        return f"{seconds}s"
    elif seconds < 3600:
        return f"{seconds//60}m {seconds%60}s"
    elif seconds < 86400:
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        return f"{hours}h {minutes}m"
    elif seconds < 604800:
        days = seconds // 86400
        hours = (seconds % 86400) // 3600
        return f"{days}d {hours}h"
    elif seconds < 2592000:
        weeks = seconds // 604800
        days = (seconds % 604800) // 86400
        return f"{weeks}w {days}d"
    else:
        months = seconds // 2592000
        weeks = (seconds % 2592000) // 604800
        return f"{months}mo {weeks}w"

# ==================== COOLDOWN CHECK FUNCTION ====================
def check_user_cooldown(user_id):
    """Check if user is in cooldown period"""
    global user_cooldowns
    
    if is_admin(user_id):
        return 0  # Admin has no cooldown
    
    if attack_cooldown <= 0:
        return 0  # Cooldown disabled
    
    if user_id in user_cooldowns:
        last_time = user_cooldowns[user_id]
        time_passed = time.time() - last_time
        if time_passed < attack_cooldown:
            return int(attack_cooldown - time_passed)  # Return remaining cooldown
    
    return 0  # No cooldown

def update_user_cooldown(user_id):
    """Update user's last attack time"""
    global user_cooldowns
    if not is_admin(user_id):  # Don't track admin cooldown
        user_cooldowns[user_id] = time.time()
        save_data()

def clean_expired_cooldowns():
    """Remove expired cooldown entries"""
    global user_cooldowns
    current_time = time.time()
    expired = []
    
    for user_id, last_time in user_cooldowns.items():
        if current_time - last_time > attack_cooldown:
            expired.append(user_id)
    
    for user_id in expired:
        del user_cooldowns[user_id]
    
    if expired:
        save_data()

# ==================== AUTHORIZATION CHECK ====================
def is_admin(user_id):
    return user_id == ADMIN_ID

def is_approved(user_id):
    if user_id == ADMIN_ID:
        return True
    
    # Check if user_id exists in approved_users (as string or int)
    str_user_id = str(user_id)
    if str_user_id in approved_users:
        user_data = approved_users[str_user_id]
        expiry = user_data.get('expiry', 0)
        if expiry == 0 or expiry > time.time():
            return True
        else:
            # Expired user - remove them
            del approved_users[str_user_id]
            save_data()
    
    return False

# ==================== START COMMAND ====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username or "NoUsername"
    first_name = update.effective_user.first_name or "User"
    
    if not is_approved(user_id) and not is_admin(user_id):
        keyboard = [[InlineKeyboardButton("ðŸ”‘ Redeem Key", callback_data="redeem_menu")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            f"{BANNER}\n\n"
            f"âŒ You are not authorized!\n\n"
            f"Please redeem a key to get access.\n"
            f"Contact owner: @SIDIKI_MUSTAFA_92",
            reply_markup=reply_markup
        )
        return
    
    if is_admin(user_id):
        # Admin panel with all stats
        active_vps = sum(1 for v in vps_servers if v.get('status') == 'active')
        total_vps = len(vps_servers)
        total_users = len(approved_users)
        total_keys = len(generated_keys)
        used_keys = sum(1 for k in generated_keys.values() if k.get('used_by'))
        
        text = f"""
{BANNER}

â•”â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•—
â•‘  ðŸ‘‘ ADMIN PANEL ðŸ‘‘            
â•šâ•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•

ðŸ“‹ AVAILABLE COMMANDS:

ðŸ” VPS MANAGEMENT:
/add_vps âž” Add new VPS
/remove_vps <ip> âž” Remove VPS
/list_vps âž” List all VPS
/test_vps âž” Test connections
/upload âž” Upload binary
/vps_stats âž” Detailed VPS stats

ðŸ”‘ KEY MANAGEMENT:
/gen <prefix> <duration> âž” Generate key
/list_key âž” List all keys
/delete_key <key> âž” Delete key
/key_stats âž” Key statistics

ðŸ‘¥ USER MANAGEMENT:
/approve <id> <duration> âž” Approve user
/disapprove <id> âž” Remove user
/list_approved âž” List approved
/broadcast <msg> âž” Broadcast
/cooldown_status âž” Check user cooldowns

âš™ï¸ CONFIGURATION:
/set_cooldown <sec> âž” Set cooldown
/setmax_duration <sec> âž” Set max time
/set_threads <num> âž” Set threads

âš¡ ATTACK:
/attack <ip> <port> <time> âž” Start attack
/status âž” Attack status
        """
    else:
        # User panel - NO VPS STATS
        user_data = approved_users.get(str(user_id), {})
        expiry = user_data.get('expiry', 0)
        expiry_text = "Never" if expiry == 0 else datetime.fromtimestamp(expiry).strftime('%Y-%m-%d %H:%M:%S')
        
        # Check user's cooldown
        cooldown_remaining = check_user_cooldown(user_id)
        cooldown_text = f"{cooldown_remaining}s" if cooldown_remaining > 0 else "Ready"
        
        text = f"""
{BANNER}

â•”â•â•â•â•â•â•â•â•â•â•â•â•â•â•—
â•‘ ðŸ‘¤ USER PANEL ðŸ‘¤                  
â•šâ•â•â•â•â•â•â•â•â•â•â•â•â•â•

ðŸ“‹ YOUR INFO:
ðŸ†” ID: {user_id}
ðŸ‘¤ Name: {first_name}
ðŸ‘¤ Username: @{username}
â±ï¸ Access Until: {expiry_text}
â±ï¸ Your Cooldown: {cooldown_text}

âš¡ AVAILABLE COMMANDS:
/attack <ip> <port> <time> âž” Start attack
/status âž” Attack status
/mycooldown âž” Check your cooldown
        """
    
    await update.message.reply_text(text)

# ==================== KEY GENERATION COMMANDS ====================
async def gen_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if not is_admin(user_id):
        await update.message.reply_text("âŒ Admin only command!")
        return
    
    if len(context.args) != 2:
        await update.message.reply_text(
            "âŒ Usage: /gen <prefix> <duration>\n\n"
            "Examples:\n"
            "/gen VIP 30d  âž” 30 days key\n"
            "/gen PREM 7d  âž” 7 days key\n"
            "/gen FREE 1h  âž” 1 hour key\n\n"
            "Duration formats: 1h, 2d, 3w, 1mo"
        )
        return
    
    prefix = context.args[0].upper()
    duration_str = context.args[1]
    
    seconds = parse_duration(duration_str)
    if seconds is None:
        await update.message.reply_text("âŒ Invalid duration! Use: 1h, 2d, 3w, 1mo")
        return
    
    # Generate unique key
    while True:
        key = generate_key(prefix)
        if key not in generated_keys:
            break
    
    generated_keys[key] = {
        'duration': seconds,
        'duration_str': duration_str,
        'created_by': user_id,
        'created_at': time.time(),
        'used_by': None,
        'used_at': None,
        'active': True,
        'prefix': prefix
    }
    save_data()
    
    expiry_date = datetime.fromtimestamp(time.time() + seconds).strftime('%Y-%m-%d %H:%M:%S')
    
    # Create fancy key card
    key_card = f"""
â•”â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•—
â•‘         ðŸ”‘ KEY GENERATED           
â• â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•£
â•‘  Key: {key}
â•‘  Duration: {duration_str} ({format_duration(seconds)})
â•‘  Expires: {expiry_date}
â•‘  Status: ðŸŸ¢ Active
â•šâ•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
    """
    
    await update.message.reply_text(key_card)
    
    # Also send as code for easy copy
    await update.message.reply_text(f"`{key}`", parse_mode="MarkdownV2")

async def redeem_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username or "NoUsername"
    first_name = update.effective_user.first_name or "User"
    
    if is_approved(user_id):
        await update.message.reply_text("âœ… You already have access! Use /start")
        return
    
    if len(context.args) != 1:
        await update.message.reply_text(
            "âŒ Usage: /redeem <key>\n\n"
            "Example: /redeem VIP-ABCD1234"
        )
        return
    
    key = context.args[0].upper()
    
    if key not in generated_keys:
        await update.message.reply_text("âŒ Invalid key!")
        return
    
    key_data = generated_keys[key]
    
    if not key_data.get('active', True):
        await update.message.reply_text("âŒ This key has been deactivated!")
        return
    
    if key_data.get('used_by') is not None:
        await update.message.reply_text("âŒ This key has already been used!")
        return
    
    # Activate user
    expiry = time.time() + key_data['duration']
    
    approved_users[str(user_id)] = {
        'expiry': expiry,
        'type': 'user',
        'added_by': 'key_redeem',
        'added_at': time.time(),
        'key_used': key
    }
    
    # Update key data
    key_data['used_by'] = user_id
    key_data['used_at'] = time.time()
    key_data['username'] = username
    key_data['first_name'] = first_name
    
    # Add to redeem log
    redeem_log.append({
        'key': key,
        'user_id': user_id,
        'username': username,
        'first_name': first_name,
        'redeemed_at': time.time(),
        'duration': key_data['duration'],
        'duration_str': key_data.get('duration_str', format_duration(key_data['duration'])),
        'expiry': expiry
    })
    
    save_data()
    
    expiry_date = datetime.fromtimestamp(expiry).strftime('%Y-%m-%d %H:%M:%S')
    
    # Success message for user
    success_msg = f"""
â•”â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•—
â•‘  âœ… KEY REDEEMED SUCCESSFULLY  
â• â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•£
â•‘  ðŸ‘¤ User: {first_name}
â•‘  ðŸ†” ID: {user_id}
â•‘  ðŸ”‘ Key: {key}
â•‘  â±ï¸ Duration: {key_data.get('duration_str', format_duration(key_data['duration']))}
â•‘  ðŸ“… Expires: {expiry_date}
â•‘  ðŸ“¢ Use /start to begin!
â•šâ•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
    """
    
    await update.message.reply_text(success_msg)
    
    # Notify admin
    try:
        admin_msg = f"""
ðŸ”‘ KEY REDEEMED

Key: {key}
User: {first_name} (@{username})
ID: {user_id}
Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
Duration: {key_data.get('duration_str', format_duration(key_data['duration']))}
Expires: {expiry_date}
        """
        await context.bot.send_message(chat_id=ADMIN_ID, text=admin_msg)
    except:
        pass

async def list_keys(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if not is_admin(user_id):
        await update.message.reply_text("âŒ Admin only command!")
        return
    
    if not generated_keys:
        await update.message.reply_text("ðŸ“­ No keys generated yet!")
        return
    
    # Statistics
    total_keys = len(generated_keys)
    used_keys = sum(1 for k in generated_keys.values() if k.get('used_by') is not None)
    unused_keys = total_keys - used_keys
    active_keys = sum(1 for k in generated_keys.values() if k.get('active', True))
    
    # Group by prefix
    prefixes = {}
    for key, data in generated_keys.items():
        prefix = key.split('-')[0]
        if prefix not in prefixes:
            prefixes[prefix] = {'total': 0, 'used': 0}
        prefixes[prefix]['total'] += 1
        if data.get('used_by'):
            prefixes[prefix]['used'] += 1
    
    prefix_text = ""
    for prefix, stats in prefixes.items():
        prefix_text += f"  {prefix}: {stats['used']}/{stats['total']} used\n"
    
    # Recent keys (last 5)
    recent_keys = sorted(generated_keys.items(), key=lambda x: x[1]['created_at'], reverse=True)[:5]
    
    recent_text = ""
    for key, data in recent_keys:
        status = "âœ… Used" if data.get('used_by') else "ðŸŸ¢ Available"
        if not data.get('active', True):
            status = "ðŸ”´ Deleted"
        user_info = f" by {data.get('username', 'Unknown')}" if data.get('used_by') else ""
        recent_text += f"  {key} - {status}{user_info}\n"
    
    stats_msg = f"""
â•”â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•—
â•‘        ðŸ“Š KEY STATISTICS           
â• â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•£
â•‘  Total Keys: {total_keys}
â•‘  Used: {used_keys}
â•‘  Unused: {unused_keys}
â•‘  Active: {active_keys}
â•‘
â•‘  BY PREFIX:
{prefix_text}
â•‘
â•‘  RECENT KEYS:
{recent_text}
â•šâ•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
    """
    
    await update.message.reply_text(stats_msg)
    
    # Send full list in parts if needed
    if total_keys > 10:
        full_list = "ðŸ“‹ ALL KEYS:\n\n"
        for key, data in sorted(generated_keys.items(), key=lambda x: x[1]['created_at'], reverse=True):
            status = "âœ…" if data.get('used_by') else "ðŸŸ¢"
            if not data.get('active', True):
                status = "ðŸ”´"
            user_info = f" by {data.get('username', 'Unknown')}" if data.get('used_by') else ""
            created = datetime.fromtimestamp(data['created_at']).strftime('%m-%d')
            full_list += f"{status} {key} ({created}){user_info}\n"
        
        # Split long messages
        if len(full_list) > 4000:
            parts = [full_list[i:i+4000] for i in range(0, len(full_list), 4000)]
            for part in parts:
                await update.message.reply_text(part)
        else:
            await update.message.reply_text(full_list)

async def delete_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if not is_admin(user_id):
        await update.message.reply_text("âŒ Admin only command!")
        return
    
    if len(context.args) != 1:
        await update.message.reply_text("âŒ Usage: /delete_key <key>\n\nExample: /delete_key VIP-ABCD1234")
        return
    
    key = context.args[0].upper()
    
    if key not in generated_keys:
        await update.message.reply_text("âŒ Key not found!")
        return
    
    key_data = generated_keys[key]
    
    # If key was used, remove user access
    if key_data.get('used_by'):
        used_user_id = str(key_data['used_by'])
        if used_user_id in approved_users:
            del approved_users[used_user_id]
            await update.message.reply_text(f"ðŸ‘¤ User {used_user_id}'s access revoked!")
    
    # Mark key as inactive
    key_data['active'] = False
    key_data['deleted_at'] = time.time()
    key_data['deleted_by'] = user_id
  
