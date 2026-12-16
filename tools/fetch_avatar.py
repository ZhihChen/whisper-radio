"""拉取 ioi 的八千代辉夜姬 Live2D 形象入库（一次性安装脚本）。

用途：把服务器上已部署的八千代资产 + 渲染依赖下载到本地仓库，使 clone 后
      免联网即可显示形象。注意：这些是第三方美术资源，再分发授权见 THIRD-PARTY.md。

流程：
  1. sudo 把 /opt/piki/... 的资产复制到 ubuntu 家目录的临时区并 chown
  2. SFTP 递归下载到本地 assets/avatar/yachiyo-kaguya/
  3. 逐文件校验大小
"""
import os
import stat
import paramiko

# 凭据不入库：从环境变量读取，避免任何明文密码/密钥进入公开仓库。
# 用法：AVATAR_SSH_HOST=... AVATAR_SSH_USER=... AVATAR_SSH_PWD=... AVATAR_SUDO_PWD=... python fetch_avatar.py
import os as _os
HOST = _os.environ.get('AVATAR_SSH_HOST', '')
USER = _os.environ.get('AVATAR_SSH_USER', '')
PWD = _os.environ.get('AVATAR_SSH_PWD', '')
SUDO_PWD = _os.environ.get('AVATAR_SUDO_PWD', '')
SUDO = "echo '%s' | sudo -S " % SUDO_PWD

# 服务器源路径
SRC = '/opt/piki/characters-source'
MODEL_ID = 'l2d-c4301ce8d41d979ec04c'
STAGE = '/home/ubuntu/_avatar_export'          # 服务器临时中转区（ubuntu 可读）
STAGE_MODEL = STAGE + '/model'
STAGE_LIBS = STAGE + '/libs'

# 本地目标
BASE = os.path.join(os.path.dirname(__file__), '..', 'assets', 'avatar', 'yachiyo-kaguya')
BASE = os.path.abspath(BASE)
LOCAL_MODEL = os.path.join(BASE, 'model')
LOCAL_LIBS = os.path.join(BASE, 'libs')


def sudo_run(client, cmd, timeout=120):
    chan = client.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command(SUDO + cmd)
    out = b''
    while True:
        if chan.recv_ready():
            out += chan.recv(65536)
        elif chan.recv_stderr_ready():
            chan.recv_stderr(65536)
        elif chan.exit_status_ready():
            break
    code = chan.recv_exit_status()
    chan.close()
    return code, out.decode('utf-8', 'replace').strip()


def sftp_walk(sftp, root):
    """递归列出 root 下所有文件的 (绝对路径, 相对路径, size)。"""
    result = []
    for name in sftp.listdir(root):
        rp = root + '/' + name
        st = sftp.stat(rp)
        if stat.S_ISDIR(st.st_mode):
            result += sftp_walk(sftp, rp)
        else:
            result.append((rp, name, st.st_size))
    return result


def main():
    if not (HOST and USER and PWD and SUDO_PWD):
        print('缺少凭据。请先设置环境变量 AVATAR_SSH_HOST / AVATAR_SSH_USER / AVATAR_SSH_PWD / AVATAR_SUDO_PWD。')
        print('注意：资产已随仓库分发，普通使用者无需运行本脚本；它仅用于从原型服务器重新抓取资产。')
        return
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username=USER, password=PWD, timeout=30)

    print('[1/3] 服务器中转准备...')
    prep = (
        'rm -rf ' + STAGE + ' && mkdir -p ' + STAGE_MODEL + ' ' + STAGE_LIBS + ' && '
        'cp -r ' + SRC + '/assets/' + MODEL_ID + '/* ' + STAGE_MODEL + '/ && '
        'cp ' + SRC + '/libs/pixi.min.js ' + SRC + '/libs/live2d.min.js ' +
        SRC + '/libs/live2dcubismcore.min.js ' + SRC + '/libs/index.min.js ' + STAGE_LIBS + '/ && '
        'cp ' + SRC + '/live2d-view.js ' + STAGE + '/ && '
        'cp ' + SRC + '/thumbnails/' + MODEL_ID + '.png ' + STAGE + '/thumbnail.png && '
        'chown -R ubuntu:ubuntu ' + STAGE
    )
    code, out = sudo_run(client, prep, timeout=180)
    if code != 0:
        print('中转失败 code=%s out=%s' % (code, out[:500]))
        client.close()
        return
    print('中转完成')

    print('[2/3] SFTP 下载...')
    sftp = client.open_sftp()
    for d in (LOCAL_MODEL, LOCAL_LIBS):
        os.makedirs(d, exist_ok=True)

    jobs = [
        (STAGE_MODEL, LOCAL_MODEL),
        (STAGE_LIBS, LOCAL_LIBS),
    ]
    ok, fail = 0, 0
    for remote_dir, local_dir in jobs:
        for rp, name, size in sftp_walk(sftp, remote_dir):
            lp = os.path.join(local_dir, name)
            try:
                sftp.get(rp, lp)
                actual = os.path.getsize(lp)
                if actual == size:
                    ok += 1
                    print('  OK  %-24s %d bytes' % (name, size))
                else:
                    fail += 1
                    print('  SIZE-MISMATCH %s exp=%d got=%d' % (name, size, actual))
            except Exception as e:
                fail += 1
                print('  FAIL %s %r' % (name, e))

    for rp, lp in [
        (STAGE + '/live2d-view.js', os.path.join(BASE, 'live2d-view.js')),
        (STAGE + '/thumbnail.png', os.path.join(BASE, 'thumbnail.png')),
    ]:
        size = sftp.stat(rp).st_size
        sftp.get(rp, lp)
        actual = os.path.getsize(lp)
        if actual == size:
            ok += 1
            print('  OK  %-24s %d bytes' % (os.path.basename(lp), size))
        else:
            fail += 1
            print('  SIZE-MISMATCH %s' % os.path.basename(lp))

    sftp.close()
    # 清理服务器中转区
    sudo_run(client, 'rm -rf ' + STAGE, timeout=60)
    client.close()

    total = sum(
        os.path.getsize(os.path.join(dp, f))
        for dp, _, fs in os.walk(BASE) for f in fs
    )
    print('[3/3] 完成：成功 %d，失败 %d，本地总计 %.1f MB' % (ok, fail, total / 1024 / 1024))
    print('目标目录:', BASE)


if __name__ == '__main__':
    main()
