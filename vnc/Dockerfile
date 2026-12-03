FROM debian:bookworm-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      tigervnc-standalone-server chromium tini procps matchbox-window-manager x11-xserver-utils \
      fonts-dejavu-core fonts-liberation fonts-noto-color-emoji ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 panel
COPY start.sh /start.sh
# Touch panel: an invisible cursor theme, so no mouse pointer is ever drawn.
COPY blank.xcursor /usr/share/icons/blank/cursors/default
RUN cd /usr/share/icons/blank/cursors && for n in default left_ptr arrow top_left_arrow pointer hand hand1 hand2 pointing_hand text xterm ibeam vertical-text wait watch progress left_ptr_watch half-busy help question_arrow whats_this crosshair cross tcross cross_reverse diamond_cross move fleur all-scroll size_all grab grabbing openhand closedhand dnd-none dnd-move dnd-copy dnd-link dnd-ask not-allowed no-drop forbidden crossed_circle circle context-menu cell plus copy alias col-resize row-resize split_h split_v n-resize s-resize e-resize w-resize ne-resize nw-resize se-resize sw-resize ew-resize ns-resize nesw-resize nwse-resize sb_h_double_arrow sb_v_double_arrow h_double_arrow v_double_arrow size_hor size_ver size_bdiag size_fdiag top_side bottom_side left_side right_side top_left_corner top_right_corner bottom_left_corner bottom_right_corner zoom-in zoom-out X_cursor pirate center_ptr right_ptr dot pencil color-picker; do \
      [ "$n" = default ] || ln -s default "$n"; done
RUN printf '[Icon Theme]\nName=blank\n' > /usr/share/icons/blank/index.theme \
 && printf 'Xcursor.theme: blank\nXcursor.size: 24\n' > /etc/X11/Xresources-blank
ENV XCURSOR_THEME=blank XCURSOR_SIZE=24
USER panel
ENTRYPOINT ["/usr/bin/tini", "--", "/start.sh"]
