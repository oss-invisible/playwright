# Linux only, as root: who the browser processes are and where the main one and the first content ones are stopped.
ps -eo pid,ppid,user,stat,wchan:32,args | grep -i '[f]irefox' | cut -c1-220
main=$(pgrep -of "firefox.*-juggler" || pgrep -of firefox)
kids=$(pgrep -f 'firefox.* -contentproc' | head -3)
for p in $main $kids; do
  echo "== pid $p kernel stack"; cat /proc/$p/stack 2>/dev/null
  echo "== pid $p user stacks"; timeout 60 gdb -batch -p $p -ex 'thread apply all bt 25' 2>/dev/null | head -150
done
