# d4rthv4der Linux live environment: root's shell is bash from the packages,
# so hand the auto-login session over to a login fish shell. That is where
# /etc/fish/conf.d/00-d4rthv4der.fish starts niri (or the installer).
exec /usr/bin/fish -l
