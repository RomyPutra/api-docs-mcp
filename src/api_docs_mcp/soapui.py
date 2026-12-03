"""Build a SoapUI (open source 5.x / ReadyAPI-importable) REST project XML from the endpoint model in core.py."""
import json
import uuid
import xml.etree.ElementTree as ET
from xml.sax.saxutils import quoteattr

CON = "http://eviware.com/soapui/config"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
ET.register_namespace("con", CON)
ET.register_namespace("xsi", XSI)


def q(tag):
    return f"{{{CON}}}{tag}"


def uid():
    return str(uuid.uuid4())


def _param(parent, name, value, style):
    p = ET.SubElement(parent, q("parameter"))
    ET.SubElement(p, q("name")).text = name
    ET.SubElement(p, q("value")).text = str(value)
    ET.SubElement(p, q("style")).text = style
    ET.SubElement(p, q("default")).text = str(value)


def _headers_fragment(headers):
    entries = "".join(f"<con:entry key={quoteattr(k)} value={quoteattr(v)}/>" for k, v in headers)
    return f'<xml-fragment xmlns:con="{CON}">{entries}</xml-fragment>'


def build_soapui_project(name, eps, base_url, auth=None):
    root = ET.Element(q("soapui-project"), {
        "id": uid(), "activeEnvironment": "Default", "name": name, "resourceRoot": "",
        "soapui-version": "5.7.2", "abortOnError": "false", "runType": "SEQUENTIAL"})
    ET.SubElement(root, q("settings"))
    iface = ET.SubElement(root, q("interface"), {
        f"{{{XSI}}}type": "con:RestService", "id": uid(), "name": name, "type": "rest",
        "wadlVersion": "http://wadl.dev.java.net/2009/02", "basePath": "", "definitionUrl": ""})
    ET.SubElement(iface, q("settings"))
    ET.SubElement(iface, q("definitionCache"), {"type": "TEXT", "rootPart": ""})
    ET.SubElement(ET.SubElement(iface, q("endpoints")), q("endpoint")).text = base_url

    bearer = bool(auth and auth.get("type") == "bearer")
    by_path = {}
    for ep in eps:
        by_path.setdefault(ep["path"], []).append(ep)

    for path, group in sorted(by_path.items()):
        res = ET.SubElement(iface, q("resource"), {"name": path, "path": path, "id": uid()})
        ET.SubElement(res, q("settings"))
        rparams = ET.SubElement(res, q("parameters"))
        for k, v in group[0]["path_vars"].items():
            _param(rparams, k, v, "TEMPLATE")

        for ep in group:
            ctype = {"json": "application/json", "urlencoded": "application/x-www-form-urlencoded",
                     "formdata": "application/x-www-form-urlencoded"}.get(ep["body_mode"], "application/json")
            meth = ET.SubElement(res, q("method"), {"name": ep["name"], "id": uid(), "method": ep["method"]})
            ET.SubElement(meth, q("settings"))
            mparams = ET.SubElement(meth, q("parameters"))
            for k, v in ep["query"]:
                _param(mparams, k, v, "QUERY")

            req = ET.SubElement(meth, q("request"), {
                "name": "Request 1", "id": uid(), "mediaType": ctype, "postQueryString": "false"})
            settings = ET.SubElement(req, q("settings"))
            headers = list(ep["headers"])
            if bearer:
                headers.append(("Authorization", "Bearer ${#Project#token}"))
            if headers:
                s = ET.SubElement(settings, q("setting"),
                                  {"id": "com.eviware.soapui.impl.wsdl.WsdlRequest@request-headers"})
                s.text = _headers_fragment(headers)
            ET.SubElement(req, q("endpoint")).text = base_url
            body = ep["body"]
            if body is not None:
                if ep["body_mode"] in ("urlencoded", "formdata") and isinstance(body, dict):
                    ET.SubElement(req, q("request")).text = "&".join(f"{k}={v}" for k, v in body.items())
                else:
                    ET.SubElement(req, q("request")).text = json.dumps(body, indent=2, ensure_ascii=False)
            else:
                ET.SubElement(req, q("request"))
            cred = ET.SubElement(req, q("credentials"))
            ET.SubElement(cred, q("authType")).text = "No Authorization"
            ET.SubElement(req, q("jmsConfig"), {"JMSDeliveryMode": "PERSISTENT"})
            ET.SubElement(req, q("jmsPropertyConfig"))
            rq = ET.SubElement(req, q("parameters"))
            for k, v in ep["query"]:
                ET.SubElement(rq, q("entry"), {"key": k, "value": str(v)})
            for k, v in ep["path_vars"].items():
                ET.SubElement(rq, q("entry"), {"key": k, "value": str(v)})

    props = ET.SubElement(root, q("properties"))
    for k, v in (("base_url", base_url), ("token", "")):
        p = ET.SubElement(props, q("property"))
        ET.SubElement(p, q("name")).text = k
        ET.SubElement(p, q("value")).text = v
    ET.SubElement(root, q("wssContainer"))
    ET.SubElement(root, q("oAuth2ProfileContainer"))
    ET.SubElement(root, q("oAuth1ProfileContainer"))

    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
