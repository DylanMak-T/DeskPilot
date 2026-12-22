import "./globals.css";
export const metadata = {
  icons: { icon: "/deskpilot.svg" },
  title: "DeskPilot · 智能电脑遥控助手",
  description: "用手机遥控 Mac，点播电影相关视频、加入腾讯会议或一键开会。",
};
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
