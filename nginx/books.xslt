<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet version="1.0"
    xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
    xmlns:str="http://exslt.org/strings"
    extension-element-prefixes="str">
  <xsl:output method="html" encoding="UTF-8"/>
  <xsl:param name="path"/>

  <xsl:template name="size">
    <xsl:param name="b"/>
    <xsl:choose>
      <xsl:when test="$b &gt;= 1048576"><xsl:value-of select="format-number($b div 1048576, '0.0')"/> МБ</xsl:when>
      <xsl:otherwise><xsl:value-of select="format-number($b div 1024, '0')"/> КБ</xsl:otherwise>
    </xsl:choose>
  </xsl:template>

  <xsl:template match="/list">
    <html><head>
      <meta charset="utf-8"/>
      <meta name="viewport" content="width=device-width,initial-scale=1"/>
      <title>Книги</title>
      <style>
        body{margin:0;font:17px -apple-system,Helvetica,Arial,sans-serif;background:#f4f4f4;color:#222}
        h1{margin:0;padding:14px 16px;font-size:15px;font-weight:normal;color:#666;background:#fff;border-bottom:1px solid #ddd;word-wrap:break-word}
        a{display:block;padding:13px 16px;background:#fff;border-bottom:1px solid #e4e4e4;color:#222;text-decoration:none;word-wrap:break-word}
        a:active{background:#e8f0fe}
        .d{font-weight:bold}
        .d:before{content:"\1F4C1\00a0"}
        .up{color:#0a64c8}
        .ext{display:inline-block;margin-left:6px;padding:1px 6px;border-radius:4px;font-size:12px;font-weight:bold;color:#fff;background:#888;vertical-align:1px}
        .epub{background:#2e8b57}.pdf{background:#c0392b}.fb2{background:#999}
        .sz{color:#999;font-size:13px;margin-left:6px}
      </style>
    </head><body>
      <h1><xsl:value-of select="$path"/></h1>
      <xsl:if test="$path = '/books/'">
        <a class="up" href="/books-all.zip">&#11015; ZIP</a>
      </xsl:if>
      <xsl:if test="$path != '/books/'">
        <a class="up" href="../">&#8592;</a>
      </xsl:if>
      <xsl:for-each select="directory">
        <xsl:sort select="."/>
        <a class="d" href="{str:encode-uri(., true())}/"><xsl:value-of select="."/></a>
      </xsl:for-each>
      <xsl:for-each select="file">
        <xsl:sort select="."/>
        <xsl:variable name="ext" select="str:tokenize(., '.')[last()]"/>
        <xsl:if test="$ext = 'epub' or $ext = 'pdf' or $ext = 'fb2' or $ext = 'mobi' or $ext = 'txt' or $ext = 'zip'">
          <a href="{str:encode-uri(., true())}">
            <xsl:value-of select="."/>
            <span class="ext {$ext}"><xsl:value-of select="$ext"/></span>
            <span class="sz"><xsl:call-template name="size"><xsl:with-param name="b" select="@size"/></xsl:call-template></span>
          </a>
        </xsl:if>
      </xsl:for-each>
    </body></html>
  </xsl:template>
</xsl:stylesheet>
