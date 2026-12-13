{
  config,
  osConfig,
  lib,
  pkgs,
  ...
}:

let
  # These are full desktop applications for the laptop. The mini host keeps
  # its small DMS/Sway profile and must not pull in Office, meetings, OBS or
  # chat clients just because Home Manager is shared.
  isMain = osConfig != null && (osConfig.networking.hostName or "") == "main";

  # WPS runs as an X11/Qt client through xwayland-satellite. Its bundled Qt
  # ships a fcitx platform input plugin, but Qt only loads it when
  # QT_IM_MODULE is set explicitly; the system does not set it (the Wayland
  # frontend uses the text-input protocol instead). Without this wrapper the
  # document input context never reaches fcitx5 and no candidate window shows.
  wpsofficeWithFcitx = pkgs.symlinkJoin {
    name = "wps-office-fcitx";
    paths = [ pkgs.wpsoffice-cn ];
    buildInputs = [ pkgs.makeWrapper ];

    postBuild = ''
      for bin in wps et wpp wpspdf; do
        wrapProgram "$out/bin/$bin" \
          --set QT_IM_MODULE fcitx \
          --set XMODIFIERS '@im=fcitx'
      done
    '';
  };

  wechatWithFcitx = pkgs.symlinkJoin {
    name = "wechat-fcitx";
    paths = [ pkgs.wechat ];
    buildInputs = [ pkgs.makeWrapper ];

    postBuild = ''
      wrapProgram "$out/bin/wechat" \
        --set QT_IM_MODULE fcitx \
        --set XMODIFIERS '@im=fcitx'
    '';
  };

  qqWithFcitx = pkgs.qq.overrideAttrs (old: {
    nativeBuildInputs =
      (old.nativeBuildInputs or [ ]) ++ [ pkgs.makeWrapper ];

    postFixup = (old.postFixup or "") + ''
      wrapProgram "$out/bin/qq" \
        --set NIXOS_OZONE_WL "" \
        --set GTK_IM_MODULE fcitx \
        --set XMODIFIERS '@im=fcitx'
    '';
  });
in
{
  config = lib.mkIf isMain {
    home.packages = with pkgs; [
      freerdp
      # Gear Lever manages hand-downloaded AppImages: it imports the file,
      # writes the desktop entry/icon into the user's own data directories and
      # can replace the AppImage when the user updates it. AppImage execution
      # itself comes from the host's `programs.appimage` binfmt, so no wrapper
      # is generated here and no SHA256 has to be pinned in Nix.
      gearlever
      obsidian
      wpsofficeWithFcitx
      qqWithFcitx
      # Niri binds `xdg-open mindwtr://capture` to Mod+A, so `xdg-open` must be
      # on the user's PATH. The Mindwtr app itself comes from a Gear Lever
      # AppImage, not from this list.
      xdg-utils
      wechatWithFcitx
      wemeet
    ];

    # Home Manager's module installs the wrapped OBS package. Do not also add
    # pkgs.obs-studio to home.packages: that would create a second unwrapped
    # entry point and bypass the module's plugin/Browser setup.
    programs.obs-studio = {
      enable = true;
      plugins = [ ];
    };

    # Default handlers for the document, image and video types the user
    # actually asked for. Firefox deliberately remains the HTTP(S) browser and
    # Nautilus remains the directory handler. Do not add a video/* wildcard:
    # these entries only claim MP4 and WebM, which Firefox can play.
    xdg.mimeApps.defaultApplications = {
      "application/pdf" = "firefox.desktop";

      "image/png" = "firefox.desktop";
      "image/jpeg" = "firefox.desktop";
      "image/webp" = "firefox.desktop";
      "image/gif" = "firefox.desktop";
      "image/svg+xml" = "firefox.desktop";

      "video/mp4" = "firefox.desktop";
      "video/webm" = "firefox.desktop";

      "application/msword" = "wps-office-wps.desktop";
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document" =
        "wps-office-wps.desktop";
      "application/vnd.ms-excel" = "wps-office-et.desktop";
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" =
        "wps-office-et.desktop";
      "application/vnd.ms-powerpoint" = "wps-office-wpp.desktop";
      "application/vnd.openxmlformats-officedocument.presentationml.presentation" =
        "wps-office-wpp.desktop";

      "x-scheme-handler/obsidian" = "md.obsidian.Obsidian.desktop";
      "x-scheme-handler/mindwtr" = "mindwtr.desktop";
    };

    # OBS expects this directory to exist before the first recording. Create
    # it only when absent; never move, overwrite or delete existing footage.
    home.activation.niriRecordingsDir = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
      recordings="$HOME/Videos/Recordings"
      if [ ! -d "$recordings" ]; then
        run mkdir -p "$recordings"
      fi
    '';
    
    # for WeQ
    home.sessionVariables = {
  WEQ_QQ_EXE = "${qqWithFcitx}/opt/QQ/qq";
};
  };
}
