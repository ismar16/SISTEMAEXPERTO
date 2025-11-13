src = 'data_backup.json'
dst = 'data_backup_utf8.json'

def main():
    # Intenta convertir desde UTF-16 (por defecto en PowerShell) a UTF-8
    with open(src, 'rb') as f:
        raw = f.read()
    try:
        text = raw.decode('utf-16')
    except UnicodeDecodeError:
        # Si no es UTF-16, intenta como UTF-8 y vuelve a escribir igual
        text = raw.decode('utf-8')
    with open(dst, 'wb') as f:
        f.write(text.encode('utf-8'))
    print(f"Re-encoded {src} -> {dst} as UTF-8")

if __name__ == '__main__':
    main()